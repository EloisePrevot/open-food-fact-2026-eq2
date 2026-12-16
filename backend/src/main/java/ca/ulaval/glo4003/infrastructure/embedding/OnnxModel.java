package ca.ulaval.glo4003.infrastructure.embedding;

import ai.djl.huggingface.tokenizers.Encoding;
import ai.djl.huggingface.tokenizers.HuggingFaceTokenizer;
import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;
import java.io.IOException;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Stream;

record OnnxModel(HuggingFaceTokenizer tokenizer, OrtEnvironment environment, OrtSession session) {

  static OnnxModel load(Path modelDirectory, EmbeddingModel embeddingModel) {
    ModelFiles files = ModelFiles.locate(modelDirectory, embeddingModel);
    OrtEnvironment environment = OrtEnvironment.getEnvironment();
    try {
      return new OnnxModel(
          HuggingFaceTokenizer.newInstance(files.tokenizer(), tokenizerOptions(embeddingModel)),
          environment,
          environment.createSession(files.model().toString(), new OrtSession.SessionOptions()));
    } catch (IOException | OrtException exception) {
      throw new EmbeddingException(
          "Chargement du modèle " + files.model() + " impossible", exception);
    }
  }

  <T> T run(Encoding[] encodings, Class<T> outputType) {
    Map<String, OnnxTensor> inputs = new HashMap<>();
    try {
      fillInputs(encodings, inputs);
      try (OrtSession.Result result = session.run(inputs)) {
        return outputType.cast(result.get(0).getValue());
      }
    } catch (OrtException exception) {
      throw new EmbeddingException("Exécution du modèle impossible", exception);
    } finally {
      inputs.values().forEach(OnnxTensor::close);
    }
  }

  private void fillInputs(Encoding[] encodings, Map<String, OnnxTensor> inputs)
      throws OrtException {
    for (String name : session.getInputNames()) {
      long[][] values = Stream.of(encodings).map(valuesOf(name)).toArray(long[][]::new);
      inputs.put(name, OnnxTensor.createTensor(environment, values));
    }
  }

  private static Function<Encoding, long[]> valuesOf(String inputName) {
    return switch (inputName) {
      case "input_ids" -> Encoding::getIds;
      case "attention_mask" -> Encoding::getAttentionMask;
      case "token_type_ids" -> Encoding::getTypeIds;
      default -> throw new EmbeddingException("Entrée ONNX non prise en charge : " + inputName);
    };
  }

  private static Map<String, String> tokenizerOptions(EmbeddingModel embeddingModel) {
    return Map.of(
        "truncation",
        "true",
        "maxLength",
        String.valueOf(embeddingModel.maxTokens()),
        "padding",
        "true");
  }
}
