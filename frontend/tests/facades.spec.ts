import { expect, test } from "@playwright/test";

const admin = process.env.REFERENCE_ADMIN_TOKEN;
test.skip(!admin, "Use a disposable catalog and reviewer key.");
test.setTimeout(60000);

test("façade pilot keeps personal approval separate from catalog access", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const login = await page.request.post("/api/v1/reference/session", {
    data: { token: admin },
  });
  expect(login.ok()).toBe(true);
  await page.goto("/admin?aba=fachadas");
  await expect(
    page.getByRole("heading", { name: "Fachadas", exact: true }),
  ).toBeVisible({ timeout: 20000 });
  await expect(page.locator(".facade-areas button")).toHaveCount(6);
  await expect(page.locator(".facade-number").first()).toHaveText("25");
  await expect(page.getByText("Meta de 125 originais")).toBeVisible();
  await page.getByText("Etapas da coleta").click();
  await expect(page.getByText("Bloqueadas", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /^Jardim América/ }).click();
  const planned = await page
    .getByText("Coleta privada", { exact: true })
    .count();
  if (planned) {
    await expect(page.locator(".facade-site")).toHaveCount(1);
    const search = page.getByLabel("Buscar endereço na coleta");
    await search.fill("uma rua inexistente");
    await expect(page.locator(".facade-site")).toHaveCount(0);
    await search.clear();
    await page.locator(".facade-site>button").click();
    await expect(page.getByText("Ver cadastro e mapa")).toBeVisible();
    await page
      .getByLabel("Justificativa e evidência")
      .fill("Tentativa de acesso sem permissão");
  } else {
    await expect(page.getByText("Preparar o piloto")).toBeVisible();
    await expect(page.getByText(/Nenhuma compra/)).toBeVisible();
  }
  // The admin credential cannot impersonate a named planner, even locally.
  const key = page.getByLabel("Chave individual", { exact: true });
  await key.fill(admin!.padEnd(32, "0"));
  await page.locator(".facade-consent input").check();
  await page
    .getByRole("button", {
      name: planned ? "Registrar conferência" : "Criar lista do piloto",
    })
    .click();
  await expect(page.getByText(/Use sua chave individual/)).toBeVisible();
  await expect(page.locator(".facade-number").nth(1)).toHaveText("0");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  expect(errors).toEqual([]);
});
