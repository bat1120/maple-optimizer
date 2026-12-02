import { describe, expect, it } from "vitest";
import { iconOf } from "./icons.jsx";

describe("템·스킬 아이콘 찾기(2026-12-02)", () => {
  const map = { "에스텔라 이어링": "E", "인보크 : 템플러 VI": "S", "인보크": "SHORT" };
  it("이름이 같으면 그 그림, HEXA 코어 줄('A VI/B VI 20→21레벨')은 앞쪽 스킬 이름 중 가장 긴 것", () => {
    expect(iconOf(map, "에스텔라 이어링")).toBe("E");
    expect(iconOf(map, "인보크 : 템플러 VI/이딕트 : 템플러 아츠 VI 20→21레벨")).toBe("S");
  });
  it("표에 없으면 그림 없음", () => {
    expect(iconOf(map, "에테르넬 메이지글러브")).toBeNull();
    expect(iconOf(null, "x")).toBeNull();
  });
});
