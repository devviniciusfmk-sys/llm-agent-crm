import { Board } from "../board/Board";
import { createApi } from "../board/api.js";
import { createFakeApi } from "../board/fake.js";
import { DealWorkspace } from "../deals/DealWorkspace";

import { DEMO_NOW } from "../demo/api.js";

const demo = import.meta.env.VITE_FAKE_API === "1";
const api = demo ? createFakeApi({ shared: true }) : createApi();

export const route = { path: "/", current: "board" as const };

export default function BoardScreen() {
  return <DealWorkspace>{open => <Board api={api} now={demo ? DEMO_NOW : undefined} onOpenDeal={open} />}</DealWorkspace>;
}
