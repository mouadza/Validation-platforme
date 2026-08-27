import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { authAPI } from "../api/index";
import LoginForm from "./LoginForm";

vi.mock("../api/index", () => ({
  authAPI: {
    requestOtp: vi.fn(),
    verifyOtp: vi.fn(),
  },
}));

vi.mock("../utils/authStorage", () => ({
  saveAuthTokens: vi.fn(),
}));

describe("LoginForm", () => {
  let container;
  let root;

  beforeEach(() => {
    globalThis.IS_REACT_ACT_ENVIRONMENT = true;
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    vi.clearAllMocks();
  });

  const changeInput = (selector, value) => {
    const input = container.querySelector(selector);
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(
        HTMLInputElement.prototype,
        "value"
      ).set;
      setter.call(input, value);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  };

  const submit = async () => {
    await act(async () => {
      container.querySelector("form").dispatchEvent(
        new Event("submit", { bubbles: true, cancelable: true })
      );
      await Promise.resolve();
    });
  };

  it("retire le message d'envoi et affiche une erreur claire si la vérification échoue", async () => {
    authAPI.requestOtp.mockResolvedValue({
      message: "Si cet email est autorise, un code OTP a ete envoye.",
    });
    authAPI.verifyOtp.mockRejectedValue({
      response: { status: 500, data: {} },
    });

    act(() => root.render(<LoginForm onLoginSuccess={vi.fn()} />));

    changeInput("#email", "user@external.stellantis.com");
    await submit();
    expect(container.textContent).toContain("un code OTP a ete envoye");

    changeInput("#otp-code", "690524");
    await submit();

    expect(container.textContent).not.toContain("un code OTP a ete envoye");
    expect(container.textContent).toContain(
      "Le service de connexion est temporairement indisponible."
    );
  });
});
