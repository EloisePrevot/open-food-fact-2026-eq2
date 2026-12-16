package ca.ulaval.glo4003.infrastructure.embedding;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;

class OnnxTextEmbedderIT {

  private static final String QUERY = "un souper réconfortant d'hiver";
  private static final float[] RECIPE_FIRST_VALUES = {
    0.65423936f, 0.20923105f, -0.18653569f, -1.29574764f, 0.35989437f
  };
  private static final float[] INGREDIENT_FIRST_VALUES = {
    0.08910301f, -0.11646617f, 0.00328619f, 0.60722214f, 0.03934132f
  };

  @Test
  void givenRecipeModel_whenEmbedding_thenVectorMatchesPythonPipeline() {
    assertMatchesPython(EmbeddingModel.RECIPES, 1024, RECIPE_FIRST_VALUES);
  }

  @Test
  void givenIngredientModel_whenEmbedding_thenVectorMatchesPythonPipeline() {
    assertMatchesPython(EmbeddingModel.INGREDIENTS, 384, INGREDIENT_FIRST_VALUES);
  }

  private static void assertMatchesPython(
      EmbeddingModel embeddingModel, int size, float[] firstValues) {
    Path modelDirectory = EmbeddingConfiguration.fromEnvironment().modelDirectory();
    assumeTrue(Files.isDirectory(modelDirectory), "Modèle fastembed absent");

    float[] vector = new OnnxTextEmbedder(modelDirectory, embeddingModel).embed(QUERY);

    assertThat(vector).hasSize(size);
    for (int index = 0; index < firstValues.length; index++) {
      assertThat(vector[index]).isCloseTo(firstValues[index], within(1e-4f));
    }
  }
}
