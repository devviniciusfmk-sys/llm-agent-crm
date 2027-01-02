import { DealDetails } from "../deals/DealDetails";
import { dealIdFrom } from "../workspace/logic.js";

export const route = { path: "/deal" };

export default function DealScreen() {
  const id = dealIdFrom(location.search);
  return id == null ? null : <DealDetails key={id} id={id} />;
}
