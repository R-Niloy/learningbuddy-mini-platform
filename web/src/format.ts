export const money = (value: number | null | undefined) =>
  value == null ? "Unconfirmed" : "$" + (value / 1e9).toFixed(6);
export const date = (value: number) => new Date(value * 1000).toLocaleString();
export const errorText = (error: unknown) =>
  error instanceof Error ? error.message : "Please try again.";
