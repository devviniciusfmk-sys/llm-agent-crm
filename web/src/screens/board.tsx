import { demo, siteDemo } from "../lib/runtime";
import { routePath } from "../nav.js";
import { Board } from "../board/Board";
import { createApi } from "../board/api.js";
import { createFakeApi } from "../board/fake.js";
import { DealWorkspace } from "../deals/DealWorkspace";
import { DEMO_NOW } from "../demo/api.js";

const api = demo ? createFakeApi({ shared: true }) : createApi();

export const route = { path: "/pipeline", current: "board" as const };

export default function BoardScreen() {
  // Deal 10 is Maya Brooks in the static sample.
  const initialDeal = siteDemo && routePath() === "/" ? 10 : undefined;
  return <DealWorkspace initialDeal={initialDeal}>
    {(open, id) => <Board api={api} selected={id} now={demo ? DEMO_NOW : undefined} onOpenDeal={open} />}
  </DealWorkspace>;
}
