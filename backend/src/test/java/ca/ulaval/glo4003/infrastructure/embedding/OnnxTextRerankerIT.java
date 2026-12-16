package ca.ulaval.glo4003.infrastructure.embedding;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;

class OnnxTextRerankerIT {

  private static final List<String> TEXTS =
      List.of("Sel de table.", "MILO.", "Sel de céleri. Celery salt.");
  private static final List<Double> PYTHON_LOGITS = List.of(-0.41345543, -3.5113351, 0.57811004);

  @Test
  void givenQueryAndTexts_whenScoring_thenScoresMatchPythonReference() {
    Path modelDirectory = EmbeddingConfiguration.fromEnvironment().modelDirectory();
    assumeTrue(Files.isDirectory(modelDirectory), "Modèle fastembed absent");

    List<Double> scores =
        new OnnxTextReranker(modelDirectory, EmbeddingModel.INGREDIENT_RERANKER)
            .score("sel", TEXTS);

    for (int index = 0; index < TEXTS.size(); index++) {
      double expected = 1 / (1 + Math.exp(-PYTHON_LOGITS.get(index)));
      assertThat(scores.get(index)).isCloseTo(expected, within(1e-4));
    }
  }
}
