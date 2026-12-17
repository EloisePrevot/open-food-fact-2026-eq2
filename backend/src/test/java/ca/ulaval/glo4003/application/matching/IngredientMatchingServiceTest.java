package ca.ulaval.glo4003.application.matching;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import ca.ulaval.glo4003.application.products.ProductRepository;
import ca.ulaval.glo4003.application.products.model.ProductDocument;
import ca.ulaval.glo4003.application.search.IngredientSearchRepository;
import ca.ulaval.glo4003.application.search.TextEmbedder;
import ca.ulaval.glo4003.application.search.TextReranker;
import ca.ulaval.glo4003.application.search.model.ProductSearchFilter;
import ca.ulaval.glo4003.application.search.model.ScoredProduct;
import ca.ulaval.glo4003.application.shared.InvalidRequestException;
import ca.ulaval.glo4003.ws.api.matching.dto.IngredientMatchRequestDto;
import ca.ulaval.glo4003.ws.api.matching.dto.IngredientMatchResponseDto;
import ca.ulaval.glo4003.ws.api.matching.dto.IngredientMatchResponseDto.IngredientCandidateDto;
import java.util.List;
import java.util.Optional;
import java.util.stream.IntStream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.invocation.InvocationOnMock;

class IngredientMatchingServiceTest {

  private static final float[] VECTOR = {0.1f, 0.2f};
  private static final String INGREDIENT = "farine tout usage";
  private static final int LIMIT = 10;

  private static final int CANDIDATES = IngredientMatchingService.RERANKED_CANDIDATES;
  private static final String ENRICHED_FLOUR_NAMES = "Farine blanche enrichie. White flour";
  private static final String RAW_FLOUR_NAMES = "Farine de blé entier. Whole wheat flour";

  private static final ProductDocument ENRICHED_FLOUR =
      new ProductDocument(
          "off:flour",
          "Farine blanche enrichie",
          List.of(ENRICHED_FLOUR_NAMES),
          false,
          "C",
          4,
          List.of("Robin Hood"));
  private static final ProductDocument RAW_FLOUR =
      new ProductDocument(
          "cnf:flour",
          "Farine de blé entier",
          List.of(RAW_FLOUR_NAMES),
          true,
          null,
          null,
          List.of());

  private IngredientSearchRepository ingredientSearchRepository;
  private ProductRepository productRepository;
  private TextEmbedder textEmbedder;
  private TextReranker textReranker;
  private IngredientMatchingService ingredientMatchingService;

  @BeforeEach
  void setUp() {
    ingredientSearchRepository = mock(IngredientSearchRepository.class);
    productRepository = mock(ProductRepository.class);
    textEmbedder = mock(TextEmbedder.class);
    textReranker = mock(TextReranker.class);
    when(textReranker.score(any(), any())).thenAnswer(IngredientMatchingServiceTest::keepOrder);
    ingredientMatchingService =
        new IngredientMatchingService(
            ingredientSearchRepository, productRepository, textEmbedder, textReranker);
  }

  @Test
  void givenIngredient_whenMatching_thenCandidatesAreReturnedInRerankedOrderWithScores() {
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR, INGREDIENT, ProductSearchFilter.none(), CANDIDATES))
        .thenReturn(
            List.of(
                new ScoredProduct("off:flour", 0.91, false),
                new ScoredProduct("cnf:flour", 0.72, true)));
    when(productRepository.findByIds(List.of("off:flour", "cnf:flour")))
        .thenReturn(List.of(RAW_FLOUR, ENRICHED_FLOUR));
    when(textReranker.score(INGREDIENT, List.of(ENRICHED_FLOUR_NAMES, RAW_FLOUR_NAMES)))
        .thenReturn(List.of(0.2, 0.95));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request(INGREDIENT, null, LIMIT));

    assertThat(response.ingredient).isEqualTo(INGREDIENT);
    assertThat(response.candidats)
        .extracting(candidate -> candidate.identifiant)
        .containsExactly("cnf:flour", "off:flour");
    assertThat(response.candidats)
        .extracting(candidate -> candidate.score)
        .containsExactly(0.95, 0.2);
    assertThat(response.candidats)
        .extracting(candidate -> candidate.produitDeBase)
        .containsExactly(true, false);
  }

  @Test
  void givenMoreCandidatesThanLimit_whenMatching_thenOnlyBestRerankedAreReturned() {
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR, INGREDIENT, ProductSearchFilter.none(), CANDIDATES))
        .thenReturn(
            List.of(
                new ScoredProduct("off:flour", 0.91, false),
                new ScoredProduct("cnf:flour", 0.72, true)));
    when(productRepository.findByIds(List.of("off:flour", "cnf:flour")))
        .thenReturn(List.of(ENRICHED_FLOUR, RAW_FLOUR));
    when(textReranker.score(INGREDIENT, List.of(ENRICHED_FLOUR_NAMES, RAW_FLOUR_NAMES)))
        .thenReturn(List.of(0.2, 0.95));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request(INGREDIENT, null, 1));

    assertThat(response.candidats)
        .extracting(candidate -> candidate.identifiant)
        .containsExactly("cnf:flour");
  }

  @Test
  void givenSameNameAndBrand_whenMatching_thenOnlyBestOneIsReturned() {
    List<String> ids = List.of("off:quebon-1", "off:quebon-2", "off:natrel");
    when(textEmbedder.embed("lait")).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR, "lait", ProductSearchFilter.none(), CANDIDATES))
        .thenReturn(ids.stream().map(id -> new ScoredProduct(id, 0.9, false)).toList());
    when(productRepository.findByIds(ids))
        .thenReturn(
            List.of(
                milk("off:quebon-1", "Lait 2%", "Québon"),
                milk("off:quebon-2", "Lait 2 %", "québon"),
                milk("off:natrel", "Lait 2%", "Natrel")));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request("lait", null, LIMIT));

    assertThat(response.candidats)
        .extracting(candidate -> candidate.identifiant)
        .containsExactly("off:quebon-1", "off:natrel");
  }

  @Test
  void givenIngredientWithQuantity_whenMatching_thenOnlyIngredientIsEmbedded() {
    String ingredientWithQuantity = "2 tasses de " + INGREDIENT;
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR, INGREDIENT, ProductSearchFilter.none(), CANDIDATES))
        .thenReturn(List.of(new ScoredProduct("off:flour", 0.91, false)));
    when(productRepository.findByIds(List.of("off:flour"))).thenReturn(List.of(ENRICHED_FLOUR));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request(ingredientWithQuantity, null, LIMIT));

    assertThat(response.ingredient).isEqualTo(ingredientWithQuantity);
    assertThat(response.candidats)
        .extracting(candidate -> candidate.identifiant)
        .containsExactly("off:flour");
  }

  @Test
  void givenIngredient_whenMatching_thenCandidatesCarryQualityIndicators() {
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR, INGREDIENT, ProductSearchFilter.none(), CANDIDATES))
        .thenReturn(
            List.of(
                new ScoredProduct("off:flour", 0.91, false),
                new ScoredProduct("cnf:flour", 0.72, true)));
    when(productRepository.findByIds(List.of("off:flour", "cnf:flour")))
        .thenReturn(List.of(ENRICHED_FLOUR, RAW_FLOUR));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request(INGREDIENT, null, LIMIT));

    IngredientCandidateDto branded = response.candidats.get(0);
    assertThat(branded.nutriScore).isEqualTo("C");
    assertThat(branded.nova).isEqualTo(4);
    assertThat(branded.marques).containsExactly("Robin Hood");

    IngredientCandidateDto missing = response.candidats.get(1);
    assertThat(missing.nutriScore).isNull();
    assertThat(missing.nova).isNull();
    assertThat(missing.marques).isEmpty();
  }

  @Test
  void givenBasicFoodFilter_whenMatching_thenFilterIsForwardedToSearch() {
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR,
            INGREDIENT,
            new ProductSearchFilter(
                Optional.of(true), Optional.empty(), List.of(), Optional.empty()),
            CANDIDATES))
        .thenReturn(List.of(new ScoredProduct("cnf:flour", 0.72, true)));
    when(productRepository.findByIds(List.of("cnf:flour"))).thenReturn(List.of(RAW_FLOUR));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request(INGREDIENT, true, LIMIT));

    assertThat(response.candidats)
        .extracting(candidate -> candidate.nomProduit)
        .containsExactly("Farine de blé entier");
  }

  @Test
  void givenScoredProductMissingFromMongo_whenMatching_thenItIsDroppedFromCandidates() {
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(
            VECTOR, INGREDIENT, ProductSearchFilter.none(), CANDIDATES))
        .thenReturn(
            List.of(
                new ScoredProduct("off:flour", 0.91, false),
                new ScoredProduct("off:missing", 0.5, false)));
    when(productRepository.findByIds(List.of("off:flour", "off:missing")))
        .thenReturn(List.of(ENRICHED_FLOUR));

    IngredientMatchResponseDto response =
        ingredientMatchingService.matchIngredient(request(INGREDIENT, null, LIMIT));

    assertThat(response.candidats)
        .extracting(candidate -> candidate.identifiant)
        .containsExactly("off:flour");
  }

  @Test
  void givenBrandQuery_whenSuggesting_thenRepositoryBrandsAreReturned() {
    when(productRepository.findBrands("gre", 10)).thenReturn(List.of("Great Value", "Green Giant"));

    assertThat(ingredientMatchingService.suggestBrands("gre", 10).marques)
        .containsExactly("Great Value", "Green Giant");
  }

  @Test
  void givenTooShortQuery_whenSuggesting_thenNoBrandsAreReturned() {
    assertThat(ingredientMatchingService.suggestBrands("g", 10).marques).isEmpty();

    verifyNoInteractions(productRepository);
  }

  @Test
  void givenNonPositiveLimit_whenSuggesting_thenDefaultLimitIsUsed() {
    when(productRepository.findBrands("great", 10)).thenReturn(List.of("Great Value"));

    assertThat(ingredientMatchingService.suggestBrands("great", 0).marques)
        .containsExactly("Great Value");
  }

  @Test
  void givenBlankIngredient_whenMatching_thenRequestIsRejected() {
    assertThatThrownBy(() -> ingredientMatchingService.matchIngredient(request("   ", null, LIMIT)))
        .isInstanceOf(InvalidRequestException.class);

    verifyNoInteractions(textEmbedder, ingredientSearchRepository, productRepository);
  }

  @Test
  void givenNonPositiveLimit_whenMatching_thenRequestIsRejected() {
    assertThatThrownBy(
            () -> ingredientMatchingService.matchIngredient(request(INGREDIENT, null, 0)))
        .isInstanceOf(InvalidRequestException.class);
  }

  @Test
  void givenNutriScoreMinFilter_whenMatching_thenAcceptedGradesAreForwardedToSearch() {
    ProductSearchFilter filter =
        new ProductSearchFilter(
            Optional.empty(), Optional.empty(), List.of("a", "b"), Optional.empty());
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(VECTOR, INGREDIENT, filter, CANDIDATES))
        .thenReturn(List.of());

    IngredientMatchRequestDto request = request(INGREDIENT, null, LIMIT);
    request.nutriScoreMin = "B";

    IngredientMatchResponseDto response = ingredientMatchingService.matchIngredient(request);

    assertThat(response.candidats).isEmpty();
  }

  @Test
  void givenInvalidNutriScoreMin_whenMatching_thenRequestIsRejectedBeforeSearching() {
    IngredientMatchRequestDto request = request(INGREDIENT, null, LIMIT);
    request.nutriScoreMin = "Z";

    assertThatThrownBy(() -> ingredientMatchingService.matchIngredient(request))
        .isInstanceOf(InvalidRequestException.class);
    verifyNoInteractions(textEmbedder, ingredientSearchRepository, productRepository);
  }

  @Test
  void givenMarqueFilter_whenMatching_thenBrandIsForwardedToSearch() {
    ProductSearchFilter filter =
        new ProductSearchFilter(
            Optional.empty(), Optional.of("robin hood"), List.of(), Optional.empty());
    when(textEmbedder.embed(INGREDIENT)).thenReturn(VECTOR);
    when(ingredientSearchRepository.searchSimilar(VECTOR, INGREDIENT, filter, CANDIDATES))
        .thenReturn(List.of(new ScoredProduct("off:flour", 0.91, false)));
    when(productRepository.findByIds(List.of("off:flour"))).thenReturn(List.of(ENRICHED_FLOUR));

    IngredientMatchRequestDto request = request(INGREDIENT, null, LIMIT);
    request.marque = "Robin Hood";

    IngredientMatchResponseDto response = ingredientMatchingService.matchIngredient(request);

    assertThat(response.candidats)
        .extracting(candidate -> candidate.identifiant)
        .containsExactly("off:flour");
  }

  private static List<Double> keepOrder(InvocationOnMock invocation) {
    List<String> texts = invocation.getArgument(1);
    return IntStream.range(0, texts.size()).mapToObj(index -> 1.0 / (index + 1)).toList();
  }

  private static IngredientMatchRequestDto request(
      String ingredient, Boolean produitDeBase, int limit) {
    IngredientMatchRequestDto request = new IngredientMatchRequestDto();
    request.ingredient = ingredient;
    request.produitDeBase = produitDeBase;
    request.limite = limit;
    return request;
  }

  private static ProductDocument milk(String identifier, String name, String brand) {
    return new ProductDocument(identifier, name, List.of(name), false, "b", 1, List.of(brand));
  }
}
