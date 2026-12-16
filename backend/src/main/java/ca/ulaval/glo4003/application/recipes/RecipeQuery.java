package ca.ulaval.glo4003.application.recipes;

import ca.ulaval.glo4003.application.search.model.RecipeSearchFilter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.regex.MatchResult;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

record RecipeQuery(String text, List<String> regimes, Optional<Integer> maxMinutes) {

  private static final int MINUTES_PER_HOUR = 60;
  private static final Map<String, Integer> NUMBER_WORDS =
      Map.of(
          "une",
          1,
          "un",
          1,
          "deux",
          2,
          "dix",
          10,
          "quinze",
          15,
          "vingt",
          20,
          "trente",
          30,
          "quarante",
          40,
          "quarante-cinq",
          45,
          "soixante",
          60);
  private static final Pattern DURATION =
      pattern(
          "(?:en\\s+|de\\s+)?(?:moins\\s+(?:de|d['’])\\s*|maximum\\s+|max\\.?\\s+|en\\s+)"
              + "(\\d{1,3}|"
              + String.join("|", NUMBER_WORDS.keySet())
              + ")\\s*(minutes?|mins?|heures?|h)");
  private static final Pattern EXCLUSION =
      pattern(
          "sans\\s+(?:viande|gluten|noix|lactose|produits?\\s+laitiers?)"
              + "(?:\\s*(?:,|et|ni)\\s*(?:sans\\s+)?"
              + "(?:viande|gluten|noix|lactose|produits?\\s+laitiers?))*");
  private static final Pattern SPACES = Pattern.compile("\\s+");
  private static final Map<String, Pattern> REGIME_WORDS = regimeWords();
  private static final Map<String, Pattern> EXCLUDED_WORDS = excludedWords();

  static RecipeQuery parse(String description) {
    String exclusions = matches(EXCLUSION, description);
    List<String> regimes =
        Stream.concat(detected(REGIME_WORDS, description), detected(EXCLUDED_WORDS, exclusions))
            .distinct()
            .toList();
    return new RecipeQuery(searchText(description), regimes, maxMinutes(description));
  }

  RecipeSearchFilter toSearchFilter(Optional<String> type) {
    return new RecipeSearchFilter(type, regimes, maxMinutes);
  }

  private static Stream<String> detected(Map<String, Pattern> words, String description) {
    return words.entrySet().stream()
        .filter(entry -> entry.getValue().matcher(description).find())
        .map(Map.Entry::getKey);
  }

  private static String matches(Pattern pattern, String description) {
    return pattern
        .matcher(description)
        .results()
        .map(MatchResult::group)
        .collect(Collectors.joining(" "));
  }

  private static String searchText(String description) {
    String withoutExclusions = EXCLUSION.matcher(description).replaceAll(" ");
    String text = DURATION.matcher(withoutExclusions).replaceAll(" ");
    String cleaned = SPACES.matcher(text).replaceAll(" ").strip();
    return cleaned.isEmpty() ? description : cleaned;
  }

  private static Optional<Integer> maxMinutes(String description) {
    Matcher duration = DURATION.matcher(description);
    if (!duration.find()) {
      return Optional.empty();
    }
    int amount = amount(duration.group(1).toLowerCase(Locale.ROOT));
    return Optional.of(duration.group(2).startsWith("h") ? amount * MINUTES_PER_HOUR : amount);
  }

  private static int amount(String number) {
    return NUMBER_WORDS.containsKey(number) ? NUMBER_WORDS.get(number) : Integer.parseInt(number);
  }

  private static Map<String, Pattern> regimeWords() {
    Map<String, Pattern> words = new LinkedHashMap<>();
    words.put("vegan", pattern("v[ée]g[ée]talien(?:ne)?s?|v[ée]gane?s?"));
    words.put("vegetarien", pattern("v[ée]g[ée]tarien(?:ne)?s?|v[ée]g[ée]"));
    words.put("halal", pattern("halal"));
    words.put("casher", pattern("casher|cacher|kasher|kosher"));
    return words;
  }

  private static Map<String, Pattern> excludedWords() {
    Map<String, Pattern> words = new LinkedHashMap<>();
    words.put("vegetarien", pattern("viande"));
    words.put("sansGluten", pattern("gluten"));
    words.put("sansNoix", pattern("noix"));
    words.put("sansLactose", pattern("lactose|produits?\\s+laitiers?"));
    return words;
  }

  private static Pattern pattern(String words) {
    return Pattern.compile(
        "(?<![\\p{L}\\d])(?:" + words + ")(?![\\p{L}\\d])",
        Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
  }
}
