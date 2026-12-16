package ca.ulaval.glo4003.infrastructure.embedding;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.stream.Stream;

record ModelFiles(Path model, Path tokenizer) {

  private static final String TOKENIZER_FILE = "tokenizer.json";
  private static final String ONNX_FOLDER = "onnx";

  static ModelFiles locate(Path directory, EmbeddingModel embeddingModel) {
    try (Stream<Path> paths = Files.walk(directory)) {
      Path model =
          paths
              .filter(path -> isModelFile(path, embeddingModel))
              .findFirst()
              .orElseThrow(() -> missingModel(directory, embeddingModel));
      return new ModelFiles(model, tokenizerOf(model, embeddingModel));
    } catch (IOException exception) {
      throw new EmbeddingException("Lecture du dossier " + directory + " impossible", exception);
    }
  }

  private static boolean isModelFile(Path path, EmbeddingModel embeddingModel) {
    return path.endsWith(embeddingModel.fileName())
        && path.toString().contains(embeddingModel.name())
        && Files.exists(tokenizerOf(path, embeddingModel));
  }

  private static Path tokenizerOf(Path model, EmbeddingModel embeddingModel) {
    return model.endsWith(Path.of(ONNX_FOLDER, embeddingModel.fileName()))
        ? model.resolveSibling("..").resolve(TOKENIZER_FILE).normalize()
        : model.resolveSibling(TOKENIZER_FILE);
  }

  private static EmbeddingException missingModel(Path directory, EmbeddingModel embeddingModel) {
    return new EmbeddingException(
        "Modèle "
            + embeddingModel.name()
            + " introuvable dans "
            + directory
            + " (EMBEDDING_MODEL_DIRECTORY)");
  }
}
