import { test } from "node:test";
import assert from "node:assert/strict";
import { display, operators } from "../src/services/display.js";
test("typed values remain distinct", () => {
  assert.equal(
    display({ type: "integer", value: "9223372036854775807" }),
    "9223372036854775807",
  );
  assert.equal(display({ type: "text", value: " a\0 " }), " a␀ ");
  assert.equal(
    new Set(
      [
        { type: "text", value: "" },
        { type: "null", value: null },
        { type: "blob", bytes: 0, value: "" },
      ].map(display),
    ).size,
    3,
  );
});
test("numeric filters exclude substring matches", () => {
  assert.ok(!operators({ mapping: "real" }).includes("contains"));
});
