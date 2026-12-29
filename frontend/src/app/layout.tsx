import "@fontsource-variable/archivo/wght.css";
import "./globals.css";
import type { Metadata } from "next";
import Shell from "@/components/Shell";

export const metadata: Metadata = { title: "Sentient Fraud Intelligence", description: "Fraud Command Centre and Investigation Copilot. Synthetic data, academic prototype." };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en" suppressHydrationWarning><body suppressHydrationWarning><Shell>{children}</Shell></body></html>;
}
