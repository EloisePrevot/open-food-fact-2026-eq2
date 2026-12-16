package ca.ulaval.glo4003.application.matching;

import ca.ulaval.glo4003.application.search.model.ProductSearchFilter;
import ca.ulaval.glo4003.application.shared.InvalidRequestException;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

/**
 * Hard filters applied by the search index. A null preference means "no constraint". When a
 * preference is set, a product that cannot prove it satisfies the constraint (missing data) is
 * rejected, so the filter always reduces the result set.
 */
public final class ProductPreferences {

  private static final List<String> NUTRI_SCORE_ORDER = List.of("a", "b", "c", "d", "e");
  private static final int NOVA_MIN = 1;
  private static final int NOVA_MAX = 4;

  private final String marque;
  private final String nutriScoreMin;
  private final Integer novaMax;

  public ProductPreferences(String marque, String nutriScoreMin, Integer novaMax) {
    this.marque = lowerCase(normalize(marque));
    this.nutriScoreMin = validNutriScore(lowerCase(normalize(nutriScoreMin)));
    this.novaMax = validNova(novaMax);
  }

  public ProductSearchFilter toSearchFilter(Optional<Boolean> produitDeBase) {
    return new ProductSearchFilter(
        produitDeBase,
        Optional.ofNullable(marque),
        acceptedNutriScores(),
        Optional.ofNullable(novaMax));
  }

  private List<String> acceptedNutriScores() {
    if (nutriScoreMin == null) {
      return List.of();
    }
    return NUTRI_SCORE_ORDER.subList(0, NUTRI_SCORE_ORDER.indexOf(nutriScoreMin) + 1);
  }

  private static String validNutriScore(String nutriScore) {
    if (nutriScore != null && !NUTRI_SCORE_ORDER.contains(nutriScore)) {
      throw new InvalidRequestException("nutriScoreMin doit être une lettre de A à E.");
    }
    return nutriScore;
  }

  private static Integer validNova(Integer nova) {
    if (nova != null && (nova < NOVA_MIN || nova > NOVA_MAX)) {
      throw new InvalidRequestException("novaMax doit être un entier de 1 à 4.");
    }
    return nova;
  }

  private static String lowerCase(String value) {
    return value == null ? null : value.toLowerCase(Locale.ROOT);
  }

  private static String normalize(String value) {
    return Optional.ofNullable(value)
        .map(String::strip)
        .filter(text -> !text.isEmpty())
        .orElse(null);
  }
}
