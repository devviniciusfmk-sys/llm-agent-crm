import { Board } from "../board/Board";
import { createApi } from "../board/api.js";
import { createFakeApi } from "../board/fake.js";
import { navigate } from "../nav.js";

// VITE_FAKE_API=1 runs the board on DEMO data while block C is not in.
const api = import.meta.env.VITE_FAKE_API === "1" ? createFakeApi({ delay: 150 }) : createApi();

export const route = { path: "/", current: "board" as const };

export default function BoardScreen() {
  return <Board api={api} onOpenDeal={(d) => navigate(`/ficha?id=${d.id}`)} />;
}
