package ca.ulaval.glo4003.application.search;

import ca.ulaval.glo4003.application.search.model.RecipeSearchDocument;
import ca.ulaval.glo4003.application.search.model.RecipeSearchFilter;
import ca.ulaval.glo4003.application.search.model.ScoredRecipe;
import java.util.List;

public interface RecipeSearchRepository {

  void replaceAll(List<RecipeSearchDocument> recipes);

  List<ScoredRecipe> searchSimilar(float[] vector, RecipeSearchFilter filter, int limit);
}
