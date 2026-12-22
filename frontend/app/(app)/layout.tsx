import { SessionGate } from "@/components/Session";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return <SessionGate>{children}</SessionGate>;
}
