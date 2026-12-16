package ca.ulaval.glo4003.application.matching;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.Test;

class ProductNamesTest {

  private static final List<String> MALTED_MILK =
      List.of("Lait malté, poudre, avec lait 2% M.G.", "Malted milk, powder, with 2% M.F. milk");

  @Test
  void givenSimpleIngredient_whenComparing_thenComponentsAreIgnored() {
    assertThat(ProductNames.comparableTo("lait 2%", MALTED_MILK))
        .isEqualTo("Lait malté, poudre. Malted milk, powder");
  }

  @Test
  void givenIngredientWithComponent_whenComparing_thenComponentsAreKept() {
    assertThat(ProductNames.comparableTo("tomates avec basilic", List.of("Tomates avec basilic")))
        .isEqualTo("Tomates avec basilic");
  }
}
