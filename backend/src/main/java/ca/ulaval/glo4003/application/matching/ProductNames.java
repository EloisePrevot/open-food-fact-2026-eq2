package ca.ulaval.glo4003.application.matching;

import java.util.List;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

final class ProductNames {

  private static final Pattern COMPONENT_WORD =
      Pattern.compile("(?<![\\p{L}])(?:avec|with)(?![\\p{L}])", Pattern.CASE_INSENSITIVE);
  private static final Pattern COMPONENTS =
      Pattern.compile(
          "[\\s,(]+(?:(?:faite?|préparée?|prepared|made)\\s+)?(?:avec|with)\\s.*$",
          Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

  private ProductNames() {}

  static String comparableTo(String query, List<String> names) {
    boolean keepsComponents = COMPONENT_WORD.matcher(query).find();
    return names.stream()
        .map(name -> keepsComponents ? name : withoutComponents(name))
        .distinct()
        .collect(Collectors.joining(". "));
  }

  private static String withoutComponents(String name) {
    String mainName = COMPONENTS.matcher(name).replaceFirst("");
    return mainName.isBlank() ? name : mainName;
  }
}
