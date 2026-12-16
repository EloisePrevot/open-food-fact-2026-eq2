package ca.ulaval.glo4003.application.matching;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import ca.ulaval.glo4003.application.search.model.ProductSearchFilter;
import ca.ulaval.glo4003.application.shared.InvalidRequestException;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class ProductPreferencesTest {

  private static ProductSearchFilter filter(ProductPreferences preferences) {
    return preferences.toSearchFilter(Optional.empty());
  }

  @Test
  void givenNoPreference_thenFilterHasNoConstraint() {
    assertThat(filter(new ProductPreferences(null, null, null)))
        .isEqualTo(ProductSearchFilter.none());
  }

  @Test
  void givenNutriScoreMin_thenBetterOrEqualGradesAreAccepted() {
    assertThat(filter(new ProductPreferences(null, "B", null)).nutriScores())
        .containsExactly("a", "b");
  }

  @Test
  void givenNovaMax_thenItIsForwarded() {
    assertThat(filter(new ProductPreferences(null, null, 2)).novaMax()).contains(2);
  }

  @Test
  void givenMarque_thenItIsStrippedAndLowerCased() {
    assertThat(filter(new ProductPreferences("  Bonduelle ", null, null)).marque())
        .contains("bonduelle");
  }

  @Test
  void givenBasicFoodPreference_thenItIsForwarded() {
    assertThat(new ProductPreferences(null, null, null).toSearchFilter(Optional.of(true)))
        .extracting(ProductSearchFilter::produitDeBase)
        .isEqualTo(Optional.of(true));
  }

  @Test
  void givenBlankNutriScoreMin_thenNoNutriScoreFilterIsApplied() {
    assertThat(filter(new ProductPreferences(null, "  ", null)).nutriScores()).isEmpty();
  }

  @Test
  void givenNutriScoreMinOutsideAToE_thenRequestIsRejected() {
    assertThatThrownBy(() -> new ProductPreferences(null, "Z", null))
        .isInstanceOf(InvalidRequestException.class);
  }

  @Test
  void givenNovaMaxBelowOne_thenRequestIsRejected() {
    assertThatThrownBy(() -> new ProductPreferences(null, null, 0))
        .isInstanceOf(InvalidRequestException.class);
  }

  @Test
  void givenNovaMaxAboveFour_thenRequestIsRejected() {
    assertThatThrownBy(() -> new ProductPreferences(null, null, 5))
        .isInstanceOf(InvalidRequestException.class);
  }

  @Test
  void givenMultipleFilters_thenAllAreForwarded() {
    assertThat(filter(new ProductPreferences("Bonduelle", "A", 1)))
        .isEqualTo(
            new ProductSearchFilter(
                Optional.empty(), Optional.of("bonduelle"), List.of("a"), Optional.of(1)));
  }
}
