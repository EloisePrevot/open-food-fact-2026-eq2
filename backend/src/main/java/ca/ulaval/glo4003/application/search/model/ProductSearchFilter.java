package ca.ulaval.glo4003.application.search.model;

import java.util.List;
import java.util.Optional;

public record ProductSearchFilter(
    Optional<Boolean> produitDeBase,
    Optional<String> marque,
    List<String> nutriScores,
    Optional<Integer> novaMax) {

  public static ProductSearchFilter none() {
    return new ProductSearchFilter(Optional.empty(), Optional.empty(), List.of(), Optional.empty());
  }
}
