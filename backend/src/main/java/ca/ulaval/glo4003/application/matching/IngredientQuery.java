package ca.ulaval.glo4003.application.matching;

import java.util.regex.Pattern;

final class IngredientQuery {

  private static final String NUMBER =
      "(?:\\d+\\s+\\d+\\s*/\\s*\\d+|\\d+\\s*/\\s*\\d+|\\d+(?:[.,]\\d+)?|[½¼¾⅓⅔⅛])";
  private static final String QUANTITY =
      "(?:"
          + NUMBER
          + "(?:\\s*(?:à|-)\\s*"
          + NUMBER
          + ")?|(?:une?|deux|trois|quatre|quelques)(?![\\p{L}]))";
  private static final String UNIT =
      "(?:c\\.\\s*à\\s*(?:soupe|thé|table|café)|cuill[eè]res?\\s*à\\s*(?:soupe|thé|table|café)"
          + "|c\\.\\s*[st]\\.|tasses?|ml|cl|dl|l|litres?|kg|mg|g|grammes?|lbs?|livres?|oz|onces?"
          + "|pinc[ée]es?|gousses?|bo[îi]tes?|conserves?|paquets?|sachets?|tranches?|morceaux?"
          + "|cups?|tablespoons?|tbsps?|teaspoons?|tsps?|ounces?|pounds?|pinch(?:es)?|cloves?"
          + "|cans?|packages?|slices?|pieces?|quarts?|pints?|sticks?|dash(?:es)?"
          + "|bouquets?|branches?|brins?|feuilles?|traits?|poign[ée]es?|verres?|pots?|bouteilles?)";
  private static final Pattern LEADING_QUANTITY =
      Pattern.compile(
          "^\\s*"
              + QUANTITY
              + "(?![\\d.,]*\\s*%)"
              + "(?:\\s*"
              + UNIT
              + "(?![\\p{L}]))?\\.?\\s*(?:(?:de|du|des|of)\\s+|d['’]\\s*)?",
          Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
  private static final Pattern EXAMPLE =
      Pattern.compile(
          "\\s*[(,;]?\\s*(?<![\\p{L}])(?:par exemple|p\\.?\\s*ex\\.|ex\\.|ex\\s*:|exemple\\s*:"
              + "|e\\.g\\.|for example|such as)(?![\\p{L}]).*$",
          Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
  private static final Pattern NUMERIC_PARENTHESES = Pattern.compile("\\([^)]*\\d[^)]*\\)");
  private static final Pattern SPACED_PERCENT = Pattern.compile("(?<=\\d)[\\s\\u00A0\\u202F]+%");
  private static final Pattern SPACES = Pattern.compile("\\s+");

  private IngredientQuery() {}

  static String withoutQuantities(String ingredient) {
    String cleaned = NUMERIC_PARENTHESES.matcher(withoutExample(ingredient)).replaceAll(" ");
    cleaned = SPACES.matcher(cleaned).replaceAll(" ");
    cleaned = LEADING_QUANTITY.matcher(cleaned).replaceFirst("").strip();
    return joinPercent(cleaned.isEmpty() ? ingredient.strip() : cleaned);
  }

  private static String withoutExample(String ingredient) {
    String cleaned = EXAMPLE.matcher(ingredient).replaceFirst("");
    return cleaned.isBlank() ? ingredient : cleaned;
  }

  private static String joinPercent(String text) {
    return SPACED_PERCENT.matcher(text).replaceAll("%");
  }
}
