import { expect, test } from "@playwright/test";
import { unlockRestricted } from "./helpers";

test("aviso interno: link protegido, consentimento, máscara e desativação", async ({ page }) => {
  const mockedPhone = "+12025550123"; // NANP test number (fictional range).
  const writes: { phone: string | null; consent_confirmed: boolean }[] = [];
  let configured = false;
  await page.route("**/v1/connections/staff-handoff", async (route) => {
    if (route.request().method() === "PUT") {
      const body = route.request().postDataJSON() as (typeof writes)[number];
      writes.push(body);
      configured = body.phone !== null;
    }
    await route.fulfill({
      json: {
        configured,
        enabled: configured,
        masked_phone: configured ? "•••• 0123" : null,
        window_open: false,
      },
    });
  });

  await page.goto("/login");
  await page.getByLabel("Login de desenvolvimento (e-mail)").fill("demo@example.test");
  await page.getByRole("button", { name: "Entrar (simulado)" }).click();
  await expect(page.getByRole("heading", { name: "Visão geral" })).toBeVisible();
  await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Conversas" }).click();
  const configLink = page.getByRole("link", { name: "Configurar avisos de atendimento" });
  await expect(configLink).toHaveAttribute("href", "/connections#avisos-atendimento");
  await configLink.click();
  await expect(page.getByLabel("WhatsApp do responsável")).toHaveCount(0);
  await unlockRestricted(page);

  const card = page.getByRole("region", { name: "Avisos de atendimento humano" });
  await expect(card.getByText(/Ele não precisa pedir atendimento nem entrar na fila/)).toBeVisible();
  await expect(card.getByText(/SAIR.*Áudios não ativam nem cancelam avisos/)).toBeVisible();
  await expect(card.getByText("Nenhum número cadastrado.")).toBeVisible();
  const save = card.getByRole("button", { name: "Salvar número" });
  const field = card.getByLabel("WhatsApp do responsável");
  const localPhone = "11900000000"; // Synthetic; requests are intercepted.
  const brazilPhone = `+55${localPhone}`;
  await expect(field).toHaveValue("+55 ");
  await card.getByRole("checkbox").check();
  await field.press("End");
  await field.pressSequentially("11");
  await expect(field).toHaveValue("+55 11");
  await expect(save).toBeDisabled();
  await field.pressSequentially(localPhone.slice(2));
  await expect(save).toBeEnabled();
  await save.click();
  await expect(card.getByRole("status")).toContainText("Nenhuma mensagem foi enviada");
  await expect(field).toHaveValue("+55 ");
  await field.fill(localPhone);
  await card.getByRole("checkbox").check();
  await save.click();
  await expect(card.getByRole("status")).toContainText("Nenhuma mensagem foi enviada");
  await field.fill(mockedPhone);
  await expect(save).toBeDisabled();
  await card.getByRole("checkbox").check();
  await expect(save).toBeEnabled();
  await save.click();
  await expect(card.getByRole("status")).toContainText("Nenhuma mensagem foi enviada");
  await expect(card.getByText("Destino: •••• 0123")).toBeVisible();
  await expect(card.getByText(/Janela de resposta fechada/)).toBeVisible();
  await expect(field).toHaveValue("+55 ");
  await expect(card.getByRole("link", { name: "Abrir fila de conversas" })).toHaveAttribute("href", "/inbox");

  await card.getByRole("button", { name: "Desativar avisos" }).click();
  await expect(card.getByRole("status")).toContainText("Avisos desativados.");
  expect(writes).toEqual([
    { phone: brazilPhone, consent_confirmed: true },
    { phone: brazilPhone, consent_confirmed: true },
    { phone: mockedPhone, consent_confirmed: true },
    { phone: null, consent_confirmed: false },
  ]);
});

test("aviso interno: cadastro indisponível não se confunde com cadastro vazio", async ({ page }) => {
  const writes: unknown[] = [];
  let configured = true;
  await page.route("**/v1/connections/staff-handoff", async (route) => {
    if (route.request().method() === "PUT") {
      writes.push(route.request().postDataJSON());
      configured = false;
    }
    await route.fulfill({ json: { configured, enabled: false, masked_phone: null, window_open: false } });
  });
  await page.goto("/login");
  await page.getByLabel("Login de desenvolvimento (e-mail)").fill("demo@example.test");
  await page.getByRole("button", { name: "Entrar (simulado)" }).click();
  await expect(page.getByRole("heading", { name: "Visão geral" })).toBeVisible();
  await page.goto("/connections#avisos-atendimento");
  await unlockRestricted(page);
  const card = page.getByRole("region", { name: "Avisos de atendimento humano" });
  await expect(card.getByText("Número cadastrado, mas indisponível para avisos.")).toBeVisible();
  await expect(card.getByText("Nenhum número cadastrado.")).toHaveCount(0);
  await expect(card.getByText("Janela de resposta fechada", { exact: false })).toHaveCount(0);
  await expect(card.getByLabel("WhatsApp do responsável")).toHaveValue("+55 ");
  await card.getByRole("button", { name: "Desativar avisos" }).click();
  await expect(card.getByText("Nenhum número cadastrado.")).toBeVisible();
  expect(writes).toEqual([{ phone: null, consent_confirmed: false }]);
});
