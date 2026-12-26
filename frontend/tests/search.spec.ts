import { test, expect } from "@playwright/test";

test("investigate, correct, confirm, export and delete", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox").fill("Av. Paulista, 1337");
  await page.getByRole("button", { name: "Identificar edifício" }).click();
  await expect(page.locator(".address")).toContainText(
    "Avenida Paulista, 1337",
  );
  await expect(page.getByText("Cobertura de evidências")).toBeVisible();
  await page.getByText(/Revisar pistas/).click();
  await page.getByRole("button", { name: "Remover Número da entrada" }).click();
  await page.getByText("Aplicar alterações").click();
  await expect(page.getByText("Identificação inconclusiva")).toBeVisible();
  await page
    .getByRole("button", { name: "Adicionar pistas", exact: true })
    .click();
  await page
    .getByLabel("Número da entrada", { exact: true })
    .last()
    .fill("1337");
  await page.getByText("Atualizar busca").click();
  await page.getByRole("button", { name: "Confirmar edifício" }).click();
  await expect(page.getByText("Confirmado por você")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByText("Exportar JSON").click();
  expect((await download).suggestedFilename()).toBe("identification.json");
  await page.reload();
  await expect(page.getByText("Confirmado por você")).toBeVisible();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Excluir" }).first().click();
  await expect(
    page.getByRole("button", { name: "Identificar edifício" }),
  ).toBeVisible();
});
test("share text and select mode without horizontal overflow", async ({
  page,
}) => {
  await page.goto("/?text=Anuncio&url=https%3A%2F%2Fexample.org");
  await expect(page.getByRole("textbox")).toHaveValue(
    "Anuncio\nhttps://example.org",
  );
  await page.getByText("Busca rápida").click();
  await page.getByText("Busca profunda").click();
  await expect(page.getByText("Busca profunda")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
