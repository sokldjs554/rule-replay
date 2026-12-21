const fields = { trip: "예약", uses: "위반", erasure: "삭제" };
const labels = {
  unknown: "확인 불가",
  pending: "처리 중",
  verified: "확인됨",
  resolved: "완료",
  violation: "위반",
};
export type Item = { case_id: string; field: keyof typeof fields };
export type Value = keyof typeof labels | number[] | null;
export function label(value: Value, absent = "판단 보류") {
  if (value === null) return absent;
  if (Array.isArray(value))
    return value.length ? value.join(", ") + "번" : "위반 없음";
  return labels[value];
}
export const id = (r: Item) => r.case_id + " " + fields[r.field];
