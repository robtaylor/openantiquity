/**
 * The notes the server gives with each terrain refusal, as `terrain/refusals.py`
 * words them. A copy for tests: the interface itself holds none.
 */
export const TILE_NOTES: Readonly<Record<string, string>> = {
  tiles_busy: "The terrain server is busy.",
  rate_limited: "The map has asked for a lot of terrain at once.",
  elevation_unavailable: "Some of the terrain here can't be read just now.",
  elevation_busy: "Some of the terrain here can't be read just now.",
  elevation_preparing: "Preparing the terrain here…",
  elevation_fetch_failed: "Some of the terrain here couldn't be fetched.",
  elevation_credentials_missing:
    "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank.",
  elevation_supply_refused: "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank.",
};

export const PROFILE_NOTES: Readonly<Record<string, string>> = {
  rate_limited: "Too many height profiles have been asked for just now.",
  elevation_unavailable: "The heights along this line can't be read just now.",
  elevation_busy: "The heights along this line can't be read just now.",
  elevation_preparing: "The heights along this line are being added now.",
  elevation_fetch_failed: "The heights along this line couldn't be fetched.",
  elevation_credentials_missing:
    "The heights along this line aren't here yet, and this copy of the site can't fetch them.",
  elevation_supply_refused: "The heights along this line aren't here yet, and this copy of the site can't fetch them.",
};
