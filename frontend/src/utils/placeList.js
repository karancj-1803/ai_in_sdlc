// Where an open dropdown list goes. It must fit without scrolling anything around it, so
// that the field stays put: below if it can, otherwise the roomier side, shortened.
const TALLEST = 224;
const SHORTEST = 76; // two options
const GAP = 6;

export const placeList = (field, view, wanted) => {
  const below = view.bottom - field.bottom;
  const above = field.top - view.top;
  const up = below < Math.min(wanted, TALLEST) + GAP && above > below;
  return { up, maxHeight: Math.max(SHORTEST, Math.min(TALLEST, (up ? above : below) - GAP)) };
};
