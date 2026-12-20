export interface SniffPoint {label: string; value: string; n: number}
/** Something near the claim that is worth checking, with its figures already in hand. */
export interface NearBy {
  question: string; assumes: string; measure: string; unit: string; place: string;
  a: {label: string; value: string}; b: {label: string; value: string};
  change: string; over_time: boolean; points: SniffPoint[]; source: {title: string; url: string};
}
export interface Sniffed {state: "sniffing" | "waiting" | "done"; finds: number; suggestions: NearBy[]}
