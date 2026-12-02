import { useEffect, useRef } from "react";
import { signInWithGoogle } from "../api/auth";

// Google Identity Services attaches this global once index.html's
// <script> tag loads - no npm package, so there's no shipped type for it.
declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (config: {
            client_id: string;
            callback: (response: { credential: string }) => void;
          }) => void;
          renderButton: (parent: HTMLElement, options: Record<string, unknown>) => void;
        };
      };
    };
  }
}

interface GoogleSignInButtonProps {
  onSuccess: () => void | Promise<void>;
}

export default function GoogleSignInButton({ onSuccess }: GoogleSignInButtonProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID;

  useEffect(() => {
    // No client ID configured, or the GIS script hasn't loaded yet (e.g.
    // blocked by an ad blocker) - render nothing rather than crash the page,
    // same "feature absent means feature silently off" pattern the backend
    // follows when GOOGLE_CLIENT_ID is unset.
    if (!clientId || !containerRef.current || !window.google) {
      return;
    }

    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: async (response) => {
        await signInWithGoogle(response.credential);
        await onSuccess();
      },
    });
    window.google.accounts.id.renderButton(containerRef.current, {
      theme: "outline",
      size: "large",
      width: 320,
    });
  }, [clientId, onSuccess]);

  if (!clientId) {
    return null;
  }

  return <div ref={containerRef} />;
}
