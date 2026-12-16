package ca.ulaval.glo4003.infrastructure.embedding;

import ai.djl.huggingface.tokenizers.Encoding;
import ca.ulaval.glo4003.application.search.TextEmbedder;
import com.google.common.base.Suppliers;
import java.nio.file.Path;
import java.util.function.Supplier;

public class OnnxTextEmbedder implements TextEmbedder {

  private final EmbeddingModel embeddingModel;
  private final Supplier<OnnxModel> model;

  public OnnxTextEmbedder(Path modelDirectory, EmbeddingModel embeddingModel) {
    this.embeddingModel = embeddingModel;
    model = Suppliers.memoize(() -> OnnxModel.load(modelDirectory, embeddingModel));
  }

  @Override
  public float[] embed(String text) {
    Encoding encoding = model.get().tokenizer().encode(embeddingModel.queryPrefix() + text);
    float[][][] tokenEmbeddings = model.get().run(new Encoding[] {encoding}, float[][][].class);
    return meanPooling(tokenEmbeddings[0], encoding.getAttentionMask());
  }

  static float[] meanPooling(float[][] tokenEmbeddings, long[] attentionMask) {
    float[] pooled = new float[tokenEmbeddings[0].length];
    long tokenCount = 0;
    for (int token = 0; token < tokenEmbeddings.length; token++) {
      if (attentionMask[token] == 0) {
        continue;
      }
      tokenCount++;
      for (int dimension = 0; dimension < pooled.length; dimension++) {
        pooled[dimension] += tokenEmbeddings[token][dimension];
      }
    }
    for (int dimension = 0; dimension < pooled.length; dimension++) {
      pooled[dimension] /= Math.max(tokenCount, 1);
    }
    return pooled;
  }
}
