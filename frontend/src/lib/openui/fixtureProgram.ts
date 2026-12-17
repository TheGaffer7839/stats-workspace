import type { Result } from "@/types/result";

/**
 * Fixture OpenUI Lang generator for testing <Renderer /> + live toolProvider
 * against the backend when THESYS_API_KEY is not configured.
 * Contains zero statistic values — every Result field is fetched via Query().
 */
export function buildFixtureOpenUIProgram(result: Result): string {
  const confidence = Number(result.params.confidence_level?.value ?? 0.95);
  const groupA =
    result.params.group_a?.value !== undefined
      ? String(result.params.group_a.value)
      : result.design.groups?.[0]?.label ?? "A";
  const groupB =
    result.params.group_b?.value !== undefined
      ? String(result.params.group_b.value)
      : result.design.groups?.[1]?.label ?? "B";

  if (result.method === "welch_t") {
    return `$confidence = ${confidence}
$groupA = ${JSON.stringify(groupA)}
$groupB = ${JSON.stringify(groupB)}
base = Query("get_result", { run_id: ${JSON.stringify(result.id)} }, {})
active = Query("rerun", { run_id: ${JSON.stringify(result.id)}, params: { confidence_level: $confidence, group_a: $groupA, group_b: $groupB } }, {})
interp = Query("interpret", { run_id: ${JSON.stringify(result.id)} }, {})
cmp = Query("compare", { a: base.id, b: active.id }, {})
insight = InsightCard(active, interp, base, 12)
chart = CompareGroups(active, base, "observations", 8)
controls = ParamsPanel(active, $confidence, $groupA, $groupB, 4)
mainRow = Grid([chart, controls], 12)
diff = RunCompareCard(cmp, 12)
root = Stack([insight, mainRow, diff])`;
  }

  return `base = Query("get_result", { run_id: ${JSON.stringify(result.id)} }, {})
interp = Query("interpret", { run_id: ${JSON.stringify(result.id)} }, {})
insight = InsightCard(base, interp, null, 12)
chart = CompareGroups(base, null, "observations", 8)
controls = ParamsPanel(base, null, null, null, 4)
mainRow = Grid([chart, controls], 12)
root = Stack([insight, mainRow])`;
}
