package ca.ulaval.glo4003.infrastructure.embedding;

import ai.djl.huggingface.tokenizers.Encoding;
import ai.djl.util.PairList;
import ca.ulaval.glo4003.application.search.TextReranker;
import com.google.common.base.Suppliers;
import java.nio.file.Path;
import java.util.List;
import java.util.function.Supplier;
import java.util.stream.Stream;

public class OnnxTextReranker implements TextReranker {

  private static final int MAX_TEXT_LENGTH = 100;

  private final Supplier<OnnxModel> model;

  public OnnxTextReranker(Path modelDirectory, EmbeddingModel embeddingModel) {
    model = Suppliers.memoize(() -> OnnxModel.load(modelDirectory, embeddingModel));
  }

  @Override
  public List<Double> score(String query, List<String> texts) {
    if (texts.isEmpty()) {
      return List.of();
    }
    Encoding[] encodings = model.get().tokenizer().batchEncode(pairs(query, texts));
    float[][] logits = model.get().run(encodings, float[][].class);
    return Stream.of(logits).map(logit -> sigmoid(logit[0])).toList();
  }

  private static PairList<String, String> pairs(String query, List<String> texts) {
    PairList<String, String> pairs = new PairList<>(texts.size());
    texts.forEach(text -> pairs.add(query, truncate(text)));
    return pairs;
  }

  private static String truncate(String text) {
    return text.substring(0, Math.min(text.length(), MAX_TEXT_LENGTH));
  }

  private static double sigmoid(double logit) {
    return 1 / (1 + Math.exp(-logit));
  }
}
