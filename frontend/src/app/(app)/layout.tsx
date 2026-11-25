import { AuthGate } from "@/components/auth-gate";

export default function ProtectedLayout({ children }: LayoutProps<"/">) {
  return <AuthGate>{children}</AuthGate>;
}
