package ca.ulaval.glo4003.application.matching;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class IngredientQueryTest {

  @Test
  void givenCupsOfFlour_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("2 tasses de farine tout usage"))
        .isEqualTo("farine tout usage");
  }

  @Test
  void givenFractionAndElidedPreposition_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("1/2 tasse d'huile d'olive extra vierge"))
        .isEqualTo("huile d'olive extra vierge");
  }

  @Test
  void givenSpoonUnit_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("1 c. à thé d'extrait de vanille"))
        .isEqualTo("extrait de vanille");
  }

  @Test
  void givenMillilitres_whenCleaning_thenDescriptiveNumberIsKept() {
    assertThat(IngredientQuery.withoutQuantities("500 ml de lait 2 %")).isEqualTo("lait 2%");
  }

  @Test
  void givenLeadingPercentage_whenCleaning_thenPercentageIsKept() {
    assertThat(IngredientQuery.withoutQuantities("2 % milk")).isEqualTo("2% milk");
    assertThat(IngredientQuery.withoutQuantities("35% cream")).isEqualTo("35% cream");
  }

  @Test
  void givenExample_whenCleaning_thenExampleIsIgnored() {
    assertThat(IngredientQuery.withoutQuantities("lait 2 % (ex. Québon)")).isEqualTo("lait 2%");
    assertThat(IngredientQuery.withoutQuantities("500 ml de lait, par exemple Natrel"))
        .isEqualTo("lait");
    assertThat(IngredientQuery.withoutQuantities("extrait de vanille"))
        .isEqualTo("extrait de vanille");
  }

  @Test
  void givenEnglishUnit_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("1 cup milk")).isEqualTo("milk");
    assertThat(IngredientQuery.withoutQuantities("1 can of black beans")).isEqualTo("black beans");
    assertThat(IngredientQuery.withoutQuantities("2 tbsp canola oil")).isEqualTo("canola oil");
  }

  @Test
  void givenClove_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("1 gousse d'ail")).isEqualTo("ail");
  }

  @Test
  void givenCan_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("1 boîte de tomates italiennes en dés"))
        .isEqualTo("tomates italiennes en dés");
  }

  @Test
  void givenPinch_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("1 pincée de sel")).isEqualTo("sel");
  }

  @Test
  void givenCountWithoutUnit_whenCleaning_thenOnlyIngredientRemains() {
    assertThat(IngredientQuery.withoutQuantities("2 oeufs")).isEqualTo("oeufs");
  }

  @Test
  void givenWordStartingLikeAUnit_whenCleaning_thenWordIsKept() {
    assertThat(IngredientQuery.withoutQuantities("1 lime")).isEqualTo("lime");
  }

  @Test
  void givenNumericParentheses_whenCleaning_thenTheyAreRemoved() {
    assertThat(IngredientQuery.withoutQuantities("1 boîte (796 ml) de tomates"))
        .isEqualTo("tomates");
  }

  @Test
  void givenNoQuantity_whenCleaning_thenIngredientIsUnchanged() {
    assertThat(IngredientQuery.withoutQuantities("beurre d'arachide crémeux"))
        .isEqualTo("beurre d'arachide crémeux");
  }

  @Test
  void givenOnlyAQuantity_whenCleaning_thenOriginalIsKept() {
    assertThat(IngredientQuery.withoutQuantities("2 tasses")).isEqualTo("2 tasses");
  }
}
