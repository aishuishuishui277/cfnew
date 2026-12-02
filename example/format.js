export const label = '本地样例';
export function summarize(value) {
  return { label, text: value.normalize('NFC'), length: [...value.normalize('NFC')].length };
}
