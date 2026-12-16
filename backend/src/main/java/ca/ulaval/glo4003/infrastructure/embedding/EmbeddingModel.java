package ca.ulaval.glo4003.infrastructure.embedding;

public record EmbeddingModel(String name, String fileName, String queryPrefix, int maxTokens) {

  public static final EmbeddingModel RECIPES =
      new EmbeddingModel("multilingual-e5-large", "model.onnx", "query: ", 512);
  public static final EmbeddingModel INGREDIENTS =
      new EmbeddingModel("paraphrase-multilingual-MiniLM-L12-v2", "model_optimized.onnx", "", 128);
  public static final EmbeddingModel INGREDIENT_RERANKER =
      new EmbeddingModel("mmarco-mMiniLMv2-L12-H384-v1", "model.onnx", "", 512);
}
