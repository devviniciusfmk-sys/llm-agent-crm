import { createApi } from "./api.js";
import { createFakeApi } from "./fake.js";

// VITE_FAKE_API=1 runs the screens on DEMO data.
export const api = import.meta.env.VITE_FAKE_API === "1" ? createFakeApi({ delay: 150 }) : createApi();
