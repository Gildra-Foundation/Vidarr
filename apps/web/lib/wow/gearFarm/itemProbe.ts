import {talentSpecThemes} from "@/lib/talentSpecThemes";

// The native variant reader always initializes role=attack. This selects
// a same-class actor only for static item metadata. Eligibility, stat checks,
// talents and healing are still evaluated on the original specialization.
export function itemProbe(theme:typeof talentSpecThemes[number]) {
  if(theme.role!=="healer") return theme.slug;
  return talentSpecThemes.find(t=>t.classId===theme.classId && ["melee","ranged"].includes(t.role))?.slug ?? theme.slug;
}
