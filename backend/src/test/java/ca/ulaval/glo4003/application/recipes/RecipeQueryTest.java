package ca.ulaval.glo4003.application.recipes;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class RecipeQueryTest {

  @Test
  void givenNoConstraint_whenParsing_thenTextIsUnchanged() {
    assertParsed("poulet aux noix", "poulet aux noix", List.of(), null);
  }

  @Test
  void givenDietWord_whenParsing_thenItFiltersAndStaysInText() {
    assertParsed("Soupe végétarienne", "Soupe végétarienne", List.of("vegetarien"), null);
    assertParsed("chili végétalien", "chili végétalien", List.of("vegan"), null);
  }

  @Test
  void givenExclusions_whenParsing_thenTheyFilterAndLeaveText() {
    assertParsed("dessert sans noix", "dessert", List.of("sansNoix"), null);
    assertParsed(
        "gâteau sans gluten ni lactose", "gâteau", List.of("sansGluten", "sansLactose"), null);
    assertParsed("déjeuner sans viande", "déjeuner", List.of("vegetarien"), null);
  }

  @Test
  void givenDuration_whenParsing_thenItBecomesMaximumMinutes() {
    assertParsed("boeuf en moins de 30 minutes", "boeuf", List.of(), 30);
    assertParsed("souper moins de 45 min", "souper", List.of(), 45);
    assertParsed("ragoût en moins d'une heure", "ragoût", List.of(), 60);
    assertParsed("pâtes en 20 minutes", "pâtes", List.of(), 20);
    assertParsed(
        "un plat léger à préparer en vingt minutes", "un plat léger à préparer", List.of(), 20);
    assertParsed("souper en quarante-cinq minutes", "souper", List.of(), 45);
  }

  @Test
  void givenOnlyConstraints_whenParsing_thenDescriptionIsStillSearched() {
    assertParsed("sans gluten", "sans gluten", List.of("sansGluten"), null);
  }

  private static void assertParsed(
      String description, String text, List<String> regimes, Integer maxMinutes) {
    assertThat(RecipeQuery.parse(description))
        .isEqualTo(new RecipeQuery(text, regimes, Optional.ofNullable(maxMinutes)));
  }
}
