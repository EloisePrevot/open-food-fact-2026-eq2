package ca.ulaval.glo4003.application.matching;

import ca.ulaval.glo4003.application.products.model.ProductDocument;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;

record DisplayedProduct(String name, Set<String> brands) {

  static DisplayedProduct of(ProductDocument product) {
    return new DisplayedProduct(
        normalize(product.nomProduit()),
        product.marques().stream().map(DisplayedProduct::normalize).collect(Collectors.toSet()));
  }

  private static String normalize(String text) {
    return String.valueOf(text).toLowerCase(Locale.ROOT).replaceAll("\\s+", "");
  }
}
