"""Table PostgreSQL typée pour l'export Open Food Facts complet.

Chaque colonne du TSV devient une colonne ``TEXT`` de ``off_products`` (nom
d'origine conservé). Aucun filtre n'est appliqué ici : la sélection des
produits nord-américains se fait dans la transformation vers MongoDB.

Rejeu par groupes : chaque produit appartient à un groupe dérivé de son code
(``hashtextextended(code) % 4096``, environ 1 100 produits par groupe sur 4,5 M).
Le fichier est copié dans une table de transit, puis l'empreinte de chaque
groupe est comparée à celle du chargement précédent (``off_groupes``) : seuls
les groupes modifiés sont remplacés. Grouper par code plutôt que par position
évite qu'une ligne ajoutée décale tous les groupes suivants.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from itertools import chain

import psycopg
from psycopg import sql

from raw_models import RawRecord

TABLE = "off_products"
STAGING_TABLE = "off_products_transit"
GROUPS_TABLE = "off_groupes"
ORDINAL_COLUMN = "record_ordinal"
GROUP_COLUMN = "groupe"
KEY_COLUMN = "code"
GROUP_COUNT = 4096


def store_off_products(connection: psycopg.Connection, records: Iterable[RawRecord]) -> int:
    """Charge le fichier OFF et ne remplace que les groupes de produits modifiés."""
    iterator = iter(records)
    first = next(iterator, None)
    columns = list(first.payload) if first else []
    create_table(connection, STAGING_TABLE, columns)
    count = _copy_rows(connection, STAGING_TABLE, columns, chain([first], iterator)) if first else 0
    groups = group_fingerprints(connection, STAGING_TABLE, columns)
    changed = changed_groups(connection, groups)
    if changed is None:
        _replace_table(connection)
    else:
        _replace_groups(connection, columns, changed)
    _save_groups(connection, groups)
    print(f"{TABLE} : {'tous' if changed is None else len(changed)} groupes remplacés sur {len(groups)}")
    return count


def group_fingerprints(connection: psycopg.Connection, table: str, columns: list[str]) -> dict[int, str]:
    """Empreinte de chaque groupe, calculée sur les valeurs seules : l'ordinal change dès qu'une ligne s'insère."""
    if not columns:
        return {}
    values = sql.SQL(", ").join(sql.Identifier(column) for column in columns)
    rows = connection.execute(
        sql.SQL(
            "SELECT {group}, md5(string_agg(md5(row({values})::text), '' ORDER BY {ordinal})) "
            "FROM {table} GROUP BY {group}"
        ).format(
            group=sql.Identifier(GROUP_COLUMN),
            values=values,
            ordinal=sql.Identifier(ORDINAL_COLUMN),
            table=sql.Identifier(table),
        )
    )
    return dict(rows)


def changed_groups(connection: psycopg.Connection, groups: dict[int, str]) -> set[int] | None:
    """Groupes à remplacer, ou ``None`` quand toute la table doit l'être."""
    previous = saved_groups(connection)
    if not previous or table_columns(connection, TABLE) != table_columns(connection, STAGING_TABLE):
        return None
    return {group for group in previous.keys() | groups.keys() if previous.get(group) != groups.get(group)}


def saved_groups(connection: psycopg.Connection) -> dict[int, str]:
    if not _exists(connection, GROUPS_TABLE) or not _exists(connection, TABLE):
        return {}
    return dict(
        connection.execute(sql.SQL("SELECT groupe, empreinte FROM {}").format(sql.Identifier(GROUPS_TABLE)))
    )


def table_columns(connection: psycopg.Connection, table: str) -> list[str]:
    rows = connection.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table,),
    )
    return [name for (name,) in rows]


def create_table(connection: psycopg.Connection, table: str, columns: list[str]) -> None:
    definitions = [sql.SQL("{} BIGINT NOT NULL").format(sql.Identifier(ORDINAL_COLUMN))]
    definitions += [sql.SQL("{} TEXT").format(sql.Identifier(column)) for column in columns]
    definitions.append(_group_definition(columns))
    connection.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier(table)))
    connection.execute(
        sql.SQL("CREATE TABLE {} ({})").format(sql.Identifier(table), sql.SQL(", ").join(definitions))
    )


def add_primary_key(connection: psycopg.Connection, table: str = TABLE) -> None:
    connection.execute(
        sql.SQL("ALTER TABLE {} ADD PRIMARY KEY ({})").format(
            sql.Identifier(table), sql.Identifier(ORDINAL_COLUMN)
        )
    )


def _group_definition(columns: list[str]) -> sql.Composable:
    key = sql.Identifier(KEY_COLUMN) if KEY_COLUMN in columns else sql.SQL("NULL")
    return sql.SQL(
        "{group} INT GENERATED ALWAYS AS (mod(abs(hashtextextended(coalesce({key}, {ordinal}::text), 0)), {count})) STORED"
    ).format(
        group=sql.Identifier(GROUP_COLUMN),
        key=key,
        ordinal=sql.Identifier(ORDINAL_COLUMN),
        count=sql.Literal(GROUP_COUNT),
    )


def _replace_table(connection: psycopg.Connection) -> None:
    connection.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier(TABLE)))
    connection.execute(
        sql.SQL("ALTER TABLE {} RENAME TO {}").format(sql.Identifier(STAGING_TABLE), sql.Identifier(TABLE))
    )
    add_primary_key(connection)


def _replace_groups(connection: psycopg.Connection, columns: list[str], changed: set[int]) -> None:
    groups = list(changed)
    connection.execute(
        sql.SQL("DELETE FROM {} WHERE {} = ANY(%s)").format(
            sql.Identifier(TABLE), sql.Identifier(GROUP_COLUMN)
        ),
        (groups,),
    )
    connection.execute(_insert_changed_rows(columns), (groups,))
    connection.execute(sql.SQL("DROP TABLE {}").format(sql.Identifier(STAGING_TABLE)))


def _insert_changed_rows(columns: list[str]) -> sql.Composed:
    """Décale les ordinaux du nouveau fichier pour qu'ils ne croisent jamais ceux qui restent."""
    data = sql.SQL(", ").join(sql.Identifier(column) for column in columns)
    return sql.SQL(
        "INSERT INTO {table} ({ordinal}, {data}) "
        "SELECT {ordinal} + (SELECT coalesce(max({ordinal}), 0) FROM {table}), {data} "
        "FROM {staging} WHERE {group} = ANY(%s)"
    ).format(
        table=sql.Identifier(TABLE),
        staging=sql.Identifier(STAGING_TABLE),
        ordinal=sql.Identifier(ORDINAL_COLUMN),
        group=sql.Identifier(GROUP_COLUMN),
        data=data,
    )


def _save_groups(connection: psycopg.Connection, groups: dict[int, str]) -> None:
    connection.execute(
        sql.SQL("CREATE TABLE IF NOT EXISTS {} (groupe INT PRIMARY KEY, empreinte TEXT NOT NULL)").format(
            sql.Identifier(GROUPS_TABLE)
        )
    )
    connection.execute(sql.SQL("TRUNCATE {}").format(sql.Identifier(GROUPS_TABLE)))
    with (
        connection.cursor() as cursor,
        cursor.copy(
            sql.SQL("COPY {} (groupe, empreinte) FROM STDIN").format(sql.Identifier(GROUPS_TABLE))
        ) as copy,
    ):
        for group, fingerprint in groups.items():
            copy.write_row((group, fingerprint))


def _exists(connection: psycopg.Connection, table: str) -> bool:
    return connection.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()[0]


def _copy_rows(
    connection: psycopg.Connection, table: str, columns: list[str], records: Iterator[RawRecord]
) -> int:
    count = 0
    with connection.cursor() as cursor, cursor.copy(_copy_statement(table, columns)) as copy:
        for record in records:
            copy.write_row(_row(record, columns))
            count += 1
    return count


def _copy_statement(table: str, columns: list[str]) -> sql.Composed:
    return sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(column) for column in [ORDINAL_COLUMN, *columns]),
    )


def _row(record: RawRecord, columns: list[str]) -> list[object]:
    return [record.ordinal, *(_value(record.payload.get(column)) for column in columns)]


def _value(value: object) -> str | None:
    """Une valeur vide du TSV reste ``""`` : la route des données brutes la restitue telle qu'acquise."""
    if value is None:
        return None
    return str(value).replace("\x00", "")
