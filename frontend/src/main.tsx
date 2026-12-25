import "@fontsource-variable/dm-sans";
import "@fontsource-variable/manrope";
import "./styles/base.css";
import "./styles/screens.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";
import { Guard } from "./components/guard";
import { ApiError } from "./lib/api";

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      // Only connection and server problems are worth trying again.
      retry: (tries, error) => tries < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <Guard><BrowserRouter><App /></BrowserRouter></Guard>
    </QueryClientProvider>
  </StrictMode>,
);
