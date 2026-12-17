package ca.ulaval.glo4003.application.matching;

import ca.ulaval.glo4003.application.products.ProductRepository;
import ca.ulaval.glo4003.application.products.model.ProductDocument;
import ca.ulaval.glo4003.application.search.IngredientSearchRepository;
import ca.ulaval.glo4003.application.search.TextEmbedder;
import ca.ulaval.glo4003.application.search.TextReranker;
import ca.ulaval.glo4003.application.search.model.ProductSearchFilter;
import ca.ulaval.glo4003.application.search.model.ScoredProduct;
import ca.ulaval.glo4003.application.shared.InvalidRequestException;
import ca.ulaval.glo4003.application.shared.NotImplementedException;
import ca.ulaval.glo4003.ws.api.matching.dto.BrandSuggestionResponseDto;
import ca.ulaval.glo4003.ws.api.matching.dto.ContainsRequestDto;
import ca.ulaval.glo4003.ws.api.matching.dto.ContainsResponseDto;
import ca.ulaval.glo4003.ws.api.matching.dto.IngredientMatchRequestDto;
import ca.ulaval.glo4003.ws.api.matching.dto.IngredientMatchResponseDto;
import ca.ulaval.glo4003.ws.api.matching.dto.IngredientMatchResponseDto.IngredientCandidateDto;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.IntStream;

public class IngredientMatchingService {

  private static final int MIN_BRAND_QUERY_LENGTH = 2;
  private static final int DEFAULT_BRAND_SUGGESTIONS = 10;
  static final int RERANKED_CANDIDATES = 30;

  private final IngredientSearchRepository ingredientSearchRepository;
  private final ProductRepository productRepository;
  private final TextEmbedder textEmbedder;
  private final TextReranker textReranker;

  public IngredientMatchingService(
      IngredientSearchRepository ingredientSearchRepository,
      ProductRepository productRepository,
      TextEmbedder textEmbedder,
      TextReranker textReranker) {
    this.ingredientSearchRepository = ingredientSearchRepository;
    this.productRepository = productRepository;
    this.textEmbedder = textEmbedder;
    this.textReranker = textReranker;
  }

  public IngredientMatchResponseDto matchIngredient(IngredientMatchRequestDto request) {
    String ingredient = validate(request);
    ProductPreferences preferences =
        new ProductPreferences(request.marque, request.nutriScoreMin, request.novaMax);
    List<ScoredProductDocument> matches =
        recommendProducts(
            ingredient, preferences, Optional.ofNullable(request.produitDeBase), request.limite);

    IngredientMatchResponseDto response = new IngredientMatchResponseDto();
    response.ingredient = ingredient;
    response.candidats = matches.stream().map(IngredientMatchingService::toCandidate).toList();
    return response;
  }

  /**
   * Finds products similar to an ingredient among those satisfying the hard preferences, which the
   * search index applies while searching, then reranks them and returns the best {@code limit}.
   */
  public List<ScoredProductDocument> recommendProducts(
      String ingredient,
      ProductPreferences preferences,
      Optional<Boolean> produitDeBase,
      int limit) {
    String query = IngredientQuery.withoutQuantities(ingredient);
    List<ProductDocument> candidates =
        findCandidates(
            query, preferences.toSearchFilter(produitDeBase), Math.max(limit, RERANKED_CANDIDATES));
    return withoutDuplicates(rerank(query, candidates)).stream().limit(limit).toList();
  }

  public BrandSuggestionResponseDto suggestBrands(String query, int limit) {
    BrandSuggestionResponseDto response = new BrandSuggestionResponseDto();
    String normalized = Optional.ofNullable(query).map(String::strip).orElse("");
    int effectiveLimit = limit <= 0 ? DEFAULT_BRAND_SUGGESTIONS : limit;
    response.marques =
        normalized.length() < MIN_BRAND_QUERY_LENGTH
            ? List.of()
            : productRepository.findBrands(normalized, effectiveLimit);
    return response;
  }

  public ContainsResponseDto findProductsContainingIngredient(ContainsRequestDto request) {
    throw new NotImplementedException();
  }

  private List<ProductDocument> findCandidates(
      String query, ProductSearchFilter filter, int candidateCount) {
    List<ScoredProduct> scoredProducts =
        ingredientSearchRepository.searchSimilar(
            textEmbedder.embed(query), query, filter, candidateCount);
    Map<String, ProductDocument> products = findByIds(scoredProducts);
    return scoredProducts.stream()
        .map(scored -> products.get(scored.identifiant()))
        .filter(Objects::nonNull)
        .toList();
  }

  private List<ScoredProductDocument> rerank(String query, List<ProductDocument> candidates) {
    List<Double> scores =
        textReranker.score(
            query,
            candidates.stream()
                .map(product -> ProductNames.comparableTo(query, product.nomsRecherche()))
                .toList());
    return IntStream.range(0, candidates.size())
        .mapToObj(index -> new ScoredProductDocument(scores.get(index), candidates.get(index)))
        .sorted(Comparator.comparingDouble(ScoredProductDocument::score).reversed())
        .toList();
  }

  private static List<ScoredProductDocument> withoutDuplicates(
      List<ScoredProductDocument> matches) {
    Set<DisplayedProduct> displayed = new HashSet<>();
    return matches.stream()
        .filter(match -> displayed.add(DisplayedProduct.of(match.product())))
        .toList();
  }

  private Map<String, ProductDocument> findByIds(List<ScoredProduct> scoredProducts) {
    List<String> ids = scoredProducts.stream().map(ScoredProduct::identifiant).toList();
    return productRepository.findByIds(ids).stream()
        .collect(Collectors.toMap(ProductDocument::identifiant, Function.identity()));
  }

  private static IngredientCandidateDto toCandidate(ScoredProductDocument scored) {
    ProductDocument product = scored.product();
    IngredientCandidateDto candidate = new IngredientCandidateDto();
    candidate.identifiant = product.identifiant();
    candidate.nomProduit = product.nomProduit();
    candidate.score = scored.score();
    candidate.produitDeBase = product.produitDeBase();
    candidate.nutriScore = product.nutriScore();
    candidate.nova = product.nova();
    candidate.marques = product.marques();
    return candidate;
  }

  private static String validate(IngredientMatchRequestDto request) {
    if (request == null || request.limite <= 0) {
      throw new InvalidRequestException("La limite doit être un entier positif.");
    }
    String ingredient = Optional.ofNullable(request.ingredient).map(String::strip).orElse("");
    if (ingredient.isEmpty()) {
      throw new InvalidRequestException("L'ingrédient est obligatoire.");
    }
    return ingredient;
  }
}
