import { expect, test } from "@playwright/test";

test("Inbox uses the masked phone instead of a missing contact name", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Login de desenvolvimento (e-mail)").fill("demo@example.test");
  await page.getByRole("button", { name: "Entrar (simulado)" }).click();
  await expect(page.getByRole("navigation", { name: "Principal" })).toBeVisible();
  const id = "b43c66ae-9c4b-4c8d-9e21-498e0a9af9e0";
  const phone = "+55 ** ****-0000";
  const row = {
    id, name: "None", phone, channel: "whatsapp", status: "bot",
    handoff_reason: null, preview: "Mensagem sintética",
    last_message_at: "2026-12-05T20:00:00Z",
    window_open: true, reply_allowed: true,
  };
  await page.route("**/v1/inbox", (route) => route.fulfill({ json: [row] }));
  await page.route(`**/v1/inbox/${id}`, (route) => route.fulfill({
    json: { ...row, name: " undefined ", ai_enabled: true, messages: [{ id: "m1", direction: "in", author: "customer", body: "Oi", created_at: row.last_message_at, status: "received", error: null }] },
  }));
  await page.goto("/inbox");
  await page.getByRole("button", { name: /0000/ }).click();
  await expect(page.getByLabel("Mensagens")).toBeVisible();
  await expect(page.getByText(phone, { exact: true })).toHaveCount(2);
  await expect(page.getByText(/^(None|undefined)$/i)).toHaveCount(0);
});
