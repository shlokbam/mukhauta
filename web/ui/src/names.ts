export const TYPES: Record<string, string> = {
  AADHAAR: "Aadhaar", PAN: "PAN", PHONE: "Phone", UPI: "UPI", EMAIL: "Email", NAME: "Name", CARD: "Card", SECRET: "Password, code or key",
  IBAN: "IBAN", NATIONAL_ID: "National ID", PASSPORT: "Passport", ACCOUNT: "Bank account", TEXT: "A label someone wrote, not your data",
};
export const ACTIONS: Record<string, string> = {
  masked: "Hidden from the AI", unmasked: "Shown to you", "given to tool": "Given to a tool", "kept from tool": "Kept from a tool",
};
