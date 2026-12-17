import { describe, expect, it } from "vitest";

import { landingPathForRole } from "../labels";
import { ASSIGNABLE_ROLES } from "../labels";

describe("landingPathForRole", () => {
  it("envía al auditor a auditoría", () => {
    expect(landingPathForRole("auditor")).toBe("/audit");
  });

  it("envía al resto de roles a consultas", () => {
    for (const role of ASSIGNABLE_ROLES) {
      if (role === "auditor") continue;
      expect(landingPathForRole(role)).toBe("/chat");
    }
  });
});
