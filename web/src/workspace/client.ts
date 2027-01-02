import { demo } from "../lib/runtime";
import { createApi } from "./api.js";
import { getDemoApi } from "../demo/api.js";

export const api = demo ? getDemoApi() : createApi();
