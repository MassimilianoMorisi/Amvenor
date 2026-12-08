"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactElement, ReactNode } from "react";

import { ApiClientError, getCurrentUser, logoutUser } from "@/lib/api";
import type { UserResponse } from "@/lib/api";

export type AuthStatus =
  | "loading"
  | "authenticated"
  | "unauthenticated"
  | "error";

export interface AuthErrorInfo {
  readonly status: number;
  readonly code: string;
  readonly message: string;
}

interface AuthState {
  readonly status: AuthStatus;
  readonly user: UserResponse | null;
  readonly error: AuthErrorInfo | null;
}

export interface AuthContextValue extends AuthState {
  readonly refreshSession: () => Promise<void>;
  readonly setAuthenticatedUser: (user: UserResponse) => void;
  readonly logout: () => Promise<void>;
}

const LOADING_STATE: AuthState = {
  status: "loading",
  user: null,
  error: null,
};

const UNAUTHENTICATED_STATE: AuthState = {
  status: "unauthenticated",
  user: null,
  error: null,
};

const AuthContext = createContext<AuthContextValue | null>(null);

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

async function resolveSessionState(
  signal: AbortSignal,
): Promise<AuthState | null> {
  try {
    const user: UserResponse = await getCurrentUser(signal);
    return {
      status: "authenticated",
      user,
      error: null,
    };
  } catch (error: unknown) {
    if (isAbortError(error)) {
      return null;
    }

    if (error instanceof ApiClientError) {
      if (error.status === 401) {
        return UNAUTHENTICATED_STATE;
      }
      return {
        status: "error",
        user: null,
        error: {
          status: error.status,
          code: error.code,
          message: error.message,
        },
      };
    }

    return {
      status: "error",
      user: null,
      error: {
        status: 0,
        code: "unexpected_error",
        message: "Unable to verify your session.",
      },
    };
  }
}

interface AuthProviderProps {
  readonly children: ReactNode;
}

export function AuthProvider({ children }: AuthProviderProps): ReactElement {
  const [state, setState] = useState<AuthState>(LOADING_STATE);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;

    void resolveSessionState(controller.signal).then(
      (nextState: AuthState | null) => {
        if (!controller.signal.aborted && nextState !== null) {
          setState(nextState);
        }
      },
    );

    return (): void => {
      controller.abort();
    };
  }, []);

  const refreshSession = useCallback(async (): Promise<void> => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;

    setState(LOADING_STATE);
    const nextState: AuthState | null = await resolveSessionState(
      controller.signal,
    );
    if (!controller.signal.aborted && nextState !== null) {
      setState(nextState);
    }
  }, []);

  const setAuthenticatedUser = useCallback((user: UserResponse): void => {
    controllerRef.current?.abort();
    setState({
      status: "authenticated",
      user,
      error: null,
    });
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    try {
      await logoutUser();
    } catch (error: unknown) {
      if (!(error instanceof ApiClientError && error.status === 401)) {
        throw error;
      }
    } finally {
      setState(UNAUTHENTICATED_STATE);
    }
  }, []);

  const value: AuthContextValue = useMemo(
    () => ({
      ...state,
      refreshSession,
      setAuthenticatedUser,
      logout,
    }),
    [logout, refreshSession, setAuthenticatedUser, state],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context: AuthContextValue | null = useContext(AuthContext);
  if (context === null) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return context;
}
