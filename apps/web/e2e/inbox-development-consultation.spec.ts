import { expect, test } from "@playwright/test";

test("Consulta de desenvolvimento tem motivo legível na caixa de conversas", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Login de desenvolvimento (e-mail)").fill("demo@example.test");
  await page.getByRole("button", { name: "Entrar (simulado)" }).click();
  await expect(page.getByRole("navigation", { name: "Principal" })).toBeVisible();
  await page.route("**/v1/inbox", (route) =>
    route.fulfill({
      json: [{
        id: "b43c66ae-9c4b-4c8d-9e21-498e0a9af9e0",
        name: "Cliente sintético de desenvolvimento",
        phone: "mascarado",
        channel: "whatsapp",
        status: "human",
        handoff_reason: "consulta_desenvolvimento",
        preview: "Interesse em avaliação",
        last_message_at: "2026-12-05T20:00:00Z",
        window_open: true,
        reply_allowed: true,
      }],
    }),
  );
  await page.goto("/inbox");
  const row = page.getByRole("button", { name: /Cliente sintético de desenvolvimento/ });
  await expect(row).toBeVisible();
  await expect(row).toContainText("Consulta de desenvolvimento solicitada");
  await expect(row).not.toContainText("consulta_desenvolvimento");
});
