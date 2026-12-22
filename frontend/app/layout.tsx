import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible_Next, Bricolage_Grotesque } from "next/font/google";
import "./globals.css";

const text = Atkinson_Hyperlegible_Next({ subsets: ["latin"], variable: "--text" });
const display = Bricolage_Grotesque({ subsets: ["latin"], variable: "--display" });

export const metadata: Metadata = {
  title: "Mira",
  description: "Talk things through out loud with an AI that knows psychology.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#cfdde8" },
    { media: "(prefers-color-scheme: dark)", color: "#101b33" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${text.variable} ${display.variable}`}>
      <body>{children}</body>
    </html>
  );
}
