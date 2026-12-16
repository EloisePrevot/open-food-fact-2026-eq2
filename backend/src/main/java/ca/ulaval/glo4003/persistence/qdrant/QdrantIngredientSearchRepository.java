package ca.ulaval.glo4003.persistence.qdrant;

import static io.qdrant.client.ConditionFactory.match;
import static io.qdrant.client.ConditionFactory.matchKeyword;
import static io.qdrant.client.ConditionFactory.matchKeywords;
import static io.qdrant.client.ConditionFactory.range;
import static io.qdrant.client.QueryFactory.nearest;
import static io.qdrant.client.QueryFactory.rrf;
import static io.qdrant.client.ValueFactory.value;
import static io.qdrant.client.WithPayloadSelectorFactory.include;

import ca.ulaval.glo4003.application.search.IngredientSearchRepository;
import ca.ulaval.glo4003.application.search.model.IngredientSearchDocument;
import ca.ulaval.glo4003.application.search.model.ProductSearchFilter;
import ca.ulaval.glo4003.application.search.model.ScoredProduct;
import ca.ulaval.glo4003.persistence.PersistenceClients;
import ca.ulaval.glo4003.persistence.PersistenceException;
import io.qdrant.client.QdrantClient;
import io.qdrant.client.grpc.Common.Filter;
import io.qdrant.client.grpc.Common.Range;
import io.qdrant.client.grpc.Points.Document;
import io.qdrant.client.grpc.Points.PrefetchQuery;
import io.qdrant.client.grpc.Points.Query;
import io.qdrant.client.grpc.Points.QueryPoints;
import io.qdrant.client.grpc.Points.Rrf;
import io.qdrant.client.grpc.Points.ScoredPoint;
import java.util.List;
import java.util.concurrent.ExecutionException;

public class QdrantIngredientSearchRepository implements IngredientSearchRepository {

  private static final String COLLECTION_NAME = "ingredients";
  private static final String IDENTIFIER_FIELD = "identifiant";
  private static final String BASIC_FOOD_FIELD = "produitDeBase";
  private static final String BRANDS_FIELD = "marques";
  private static final String NUTRI_SCORE_FIELD = "nutriScore";
  private static final String NOVA_FIELD = "nova";
  private static final String NAME_VECTOR = "nom";
  private static final String TEXT_VECTOR = "texte";
  private static final String KEYWORD_VECTOR = "mots";
  private static final String KEYWORD_MODEL = "qdrant/bm25";
  private static final String KEYWORD_LANGUAGE = "french";
  private static final int FUSION_RANK_CONSTANT = 10;
  private static final List<Float> FUSION_WEIGHTS = List.of(1f, 1f, 3f);
  private static final Rrf WEIGHTED_FUSION =
      Rrf.newBuilder().setK(FUSION_RANK_CONSTANT).addAllWeights(FUSION_WEIGHTS).build();

  private final QdrantClient qdrantClient;

  public QdrantIngredientSearchRepository(PersistenceClients persistenceClients) {
    qdrantClient = persistenceClients.qdrantClient();
  }

  @Override
  public void replaceAll(List<IngredientSearchDocument> ingredients) {
    throw new UnsupportedOperationException("Not implemented");
  }

  @Override
  public List<ScoredProduct> searchSimilar(
      float[] vector, String keywords, ProductSearchFilter filter, int limit) {
    try {
      return qdrantClient.queryAsync(query(vector, keywords, filter, limit)).get().stream()
          .map(QdrantIngredientSearchRepository::toScoredProduct)
          .toList();
    } catch (ExecutionException exception) {
      throw new PersistenceException("Recherche Qdrant impossible", exception);
    } catch (InterruptedException exception) {
      Thread.currentThread().interrupt();
      throw new PersistenceException("Recherche Qdrant interrompue", exception);
    }
  }

  private static QueryPoints query(
      float[] vector, String keywords, ProductSearchFilter searchFilter, int limit) {
    Filter filter = filter(searchFilter);
    return QueryPoints.newBuilder()
        .setCollectionName(COLLECTION_NAME)
        .addPrefetch(prefetch(nearest(vector), NAME_VECTOR, filter, limit))
        .addPrefetch(prefetch(nearest(vector), TEXT_VECTOR, filter, limit))
        .addPrefetch(prefetch(nearest(keywordDocument(keywords)), KEYWORD_VECTOR, filter, limit))
        .setQuery(rrf(WEIGHTED_FUSION))
        .setLimit(limit)
        .setWithPayload(include(List.of(IDENTIFIER_FIELD, BASIC_FOOD_FIELD)))
        .build();
  }

  private static PrefetchQuery prefetch(Query query, String vectorName, Filter filter, int limit) {
    return PrefetchQuery.newBuilder()
        .setQuery(query)
        .setUsing(vectorName)
        .setFilter(filter)
        .setLimit(limit)
        .build();
  }

  private static Filter filter(ProductSearchFilter searchFilter) {
    Filter.Builder filter = Filter.newBuilder();
    searchFilter.produitDeBase().ifPresent(basic -> filter.addMust(match(BASIC_FOOD_FIELD, basic)));
    searchFilter.marque().ifPresent(brand -> filter.addMust(matchKeyword(BRANDS_FIELD, brand)));
    if (!searchFilter.nutriScores().isEmpty()) {
      filter.addMust(matchKeywords(NUTRI_SCORE_FIELD, searchFilter.nutriScores()));
    }
    searchFilter
        .novaMax()
        .ifPresent(
            nova -> filter.addMust(range(NOVA_FIELD, Range.newBuilder().setLte(nova).build())));
    return filter.build();
  }

  private static Document keywordDocument(String keywords) {
    return Document.newBuilder()
        .setText(keywords)
        .setModel(KEYWORD_MODEL)
        .putOptions("language", value(KEYWORD_LANGUAGE))
        .build();
  }

  private static ScoredProduct toScoredProduct(ScoredPoint point) {
    return new ScoredProduct(
        point.getPayloadMap().get(IDENTIFIER_FIELD).getStringValue(),
        point.getScore(),
        point.getPayloadMap().get(BASIC_FOOD_FIELD).getBoolValue());
  }
}
