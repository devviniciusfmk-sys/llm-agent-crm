import { DealWorkspace } from "../deals/DealWorkspace";
import { Board } from "../board/Board";
import { createApi } from "../board/api.js";
import { createFakeApi } from "../board/fake.js";

// VITE_FAKE_API=1 runs the board on DEMO data while block C is not in.
const api = import.meta.env.VITE_FAKE_API === "1" ? createFakeApi({ shared: true }) : createApi();

export const route = { path: "/", current: "board" as const };

export default function BoardScreen() {
  return <DealWorkspace>{open => <Board api={api} onOpenDeal={open} />}</DealWorkspace>;
}
