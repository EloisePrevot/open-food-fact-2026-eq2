package ca.ulaval.glo4003.application.search;

import java.util.List;

public interface TextReranker {

  /** Scores how well each text answers the query, between 0 and 1, in the order of the texts. */
  List<Double> score(String query, List<String> texts);
}
