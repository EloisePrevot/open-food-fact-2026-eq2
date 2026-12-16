package ca.ulaval.glo4003.application.search.model;

import java.util.List;
import java.util.Optional;

public record RecipeSearchFilter(
    Optional<String> type, List<String> regimes, Optional<Integer> maxMinutes) {}
