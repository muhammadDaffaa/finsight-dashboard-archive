import { readdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { unified } from 'unified';
import remarkGfm from 'remark-gfm';
import remarkParse from 'remark-parse';

type MarkdownNode = {
    type: string;
    value?: string;
    children?: MarkdownNode[];
};

export type BudgetLine = { category: string; budget: number };
export type Transaction = {
    date: string;
    description: string;
    amount: number;
    category: string;
    account: string;
    type: 'income' | 'expense';
    tags: string;
    flowKind: 'consumption' | 'debt_repayment' | 'investment';
};
export type CategoryProgress = BudgetLine & { spent: number; percent: number };
export type AssetLiabilitySnapshot = { date: string; month: string; assets: number; liabilities: number };
export type AccountBalance = { account: string; balance: number; asOf?: string | null };
export type LiabilityItem = { name: string; amount: number; originalAmount: number | null; monthlyPayment: number | null; dueDate: string | null; paymentDay: number | null };
export type CreditCardUsage = { balance: number; limit: number; utilizationPercent: number; available: number; dueDate: string | null };
export type UpcomingPayment = { name: string; amount: number; dueDate: string; source: string };
export type AssetOverview = {
    generatedDate: string | null;
    totalAssetsIdr: number | null;
    totalAssetsBuybackIdr: number | null;
    totalLiabilitiesIdr: number | null;
    netWorthSellIdr: number | null;
    liquidIdr: number | null;
    arciGoldIdr: number | null;
    arciGoldSourceDate: string | null;
    antamGoldIdr: number | null;
    antamGoldSourceDate: string | null;
    liabilitiesUpdatedAt: string | null;
    usStocksUsd: number | null;
    usStockTickers: string[];
    indoStocksIdr: number | null;
    activeLiabilities: LiabilityItem[];
    settledLiabilities: string[];
    creditCardUsage: CreditCardUsage | null;
    upcomingPayments: UpcomingPayment[];
};
export type SavingsGoalPhase = { name: string; target: number; detail: string };
export type SavingsGoal = {
    name: string;
    current: number | null;
    target: number | null;
    monthlyAllocation: number | null;
    deadline: string | null;
    detail: string | null;
    activePhase: string | null;
    phases: SavingsGoalPhase[];
};

const vaultPath = process.env.FINSIGHT_VAULT_PATH ?? '/home/raspi/Documents/Obsidian/Finsight';
const markdown = unified().use(remarkParse).use(remarkGfm);
const execFileAsync = promisify(execFile);
const nonConsumptionCategories = new Set(['Debt Settlement', 'Financial Allocation']);

function textOf(node: MarkdownNode): string {
    if (node.type === 'text' || node.type === 'inlineCode') return node.value ?? '';
    if (node.type === 'break') return ' ';
    return (node.children ?? []).map(textOf).join('');
}

function cellsOf(node: MarkdownNode): string[] {
    return (node.children ?? []).map((cell) => textOf(cell).trim());
}

function normalizeMarkdownTables(source: string): string {
    const lines = source.split(/\r?\n/).map((line) => line.replace(/^\|{2,}/, '|'));
    const tableCells = (line: string) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|');

    for (let index = 0; index < lines.length - 1; index += 1) {
        const header = lines[index].trim();
        const separator = lines[index + 1].trim();
        if (!header.startsWith('|') || !separator.startsWith('|')) continue;

        const headers = tableCells(header);
        const separators = tableCells(separator);
        if (headers.length === separators.length || !separators.every((cell) => /^\s*:?-{3,}:?\s*$/.test(cell))) continue;
        lines[index + 1] = `| ${headers.map(() => '---').join(' | ')} |`;
    }

    return lines.join('\n');
}

function parseMarkdown(source: string): MarkdownNode {
    return markdown.parse(normalizeMarkdownTables(source)) as unknown as MarkdownNode;
}

function parseRupiah(value: string): number {
    return Number(value.replace(/[^\d-]/g, '')) || 0;
}

function isDateKey(value: string): boolean {
    return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(new Date(`${value}T00:00:00`).getTime());
}

function parseFrontmatter(source: string): Record<string, string> {
    const match = source.match(/^\uFEFF?---\s*\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/);
    if (!match) return {};
    return Object.fromEntries(match[1].split(/\r?\n/).flatMap((line) => {
        const field = line.match(/^([\w-]+):\s*(.*?)\s*$/);
        if (!field) return [];
        return [[field[1].toLocaleLowerCase('id'), field[2].replace(/^(?:"(.*)"|'(.*)')$/, '$1$2')]];
    }));
}

function transactionType(value: string): Transaction['type'] | null {
    switch (value.trim().toLocaleLowerCase('id')) {
        case 'income':
        case 'inflow':
        case 'masuk':
        case 'pemasukan':
            return 'income';
        case 'expense':
        case 'outflow':
        case 'keluar':
        case 'pengeluaran':
            return 'expense';
        default:
            return null;
    }
}

function transactionFromFrontmatter(source: string): Transaction | null {
    const fields = parseFrontmatter(source);
    const type = transactionType(fields.type ?? fields.tipe ?? '');
    const amount = parseRupiah(fields.amount ?? fields.jumlah ?? '');
    const date = fields.date ?? fields.tanggal ?? '';
    if (!type || amount <= 0 || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
    const heading = source.match(/^#\s+(.+)$/m)?.[1]?.trim() ?? '';
    const category = fields.category ?? fields.kategori ?? 'Lainnya';
    return {
        date,
        description: (fields.description ?? fields.deskripsi ?? heading) || category,
        amount,
        category,
        account: fields.account ?? fields.akun ?? fields.bank ?? 'Tidak ditentukan',
        type,
        tags: fields.tags ?? '',
        flowKind: flowKindForCategory(category),
    };
}

export function parseTransactionMarkdown(source: string): Transaction | null {
    return transactionFromFrontmatter(source);
}

export function parseAccountMarkdown(source: string): AccountBalance | null {
    const fields = parseFrontmatter(source);
    const account = fields.account ?? fields.akun ?? fields.bank ?? '';
    const rawBalance = fields.balance ?? fields.saldo ?? '';
    if (!account || !rawBalance) return null;
    return { account, balance: parseRupiah(rawBalance) };
}

function parseAccountBalances(source: string): AccountBalance[] {
    const tree = parseMarkdown(source);
    let inAccountBalanceSection = false;
    let accountBalanceAsOf: string | null = null;
    const balances: AccountBalance[] = [];

    for (const node of tree.children ?? []) {
        if (node.type === 'heading') {
            const heading = textOf(node).trim();
            inAccountBalanceSection = heading.toLocaleLowerCase('id').startsWith('saldo akun');
            if (inAccountBalanceSection) {
                balances.length = 0;
                accountBalanceAsOf = heading.match(/\d{4}-\d{2}-\d{2}/)?.[0] ?? null;
            }
            continue;
        }
        if (node.type !== 'table' || !inAccountBalanceSection) continue;

        const rows = node.children ?? [];
        const headers = cellsOf(rows[0] ?? { type: 'row' }).map((cell) => cell.toLocaleLowerCase('id'));
        const accountIndex = headers.indexOf('akun');
        const balanceIndex = headers.indexOf('saldo');
        if (accountIndex < 0 || balanceIndex < 0) continue;

        for (const row of rows.slice(1)) {
            const cells = cellsOf(row);
            const account = cells[accountIndex] ?? '';
            const balanceText = cells[balanceIndex] ?? '';
            if (!account || account.toLocaleLowerCase('id').startsWith('total') || !balanceText) continue;
            balances.push({ account, balance: parseRupiah(balanceText), asOf: accountBalanceAsOf });
        }
    }

    return balances;
}

function markdownSection(source: string, heading: string): string {
    const lines = source.split(/\r?\n/);
    const start = lines.findIndex((line) => line.startsWith(heading));
    if (start < 0) return '';
    const nextSection = lines.slice(start + 1).findIndex((line) => /^##\s/.test(line));
    return lines.slice(start + 1, nextSection < 0 ? undefined : start + 1 + nextSection).join('\n');
}

function labeledRupiah(source: string, label: string): number | null {
    const match = source.match(new RegExp(`\\*\\*${label}:\\*\\*\\s*Rp\\s*([\\d.]+)`, 'i'));
    return match ? parseRupiah(match[1]) : null;
}

function parseEmergencyPhases(source: string): SavingsGoalPhase[] {
    const tree = markdown.parse(source) as unknown as MarkdownNode;
    let inPhaseTable = false;
    const phases: SavingsGoalPhase[] = [];

    for (const node of tree.children ?? []) {
        if (node.type === 'heading') {
            inPhaseTable = textOf(node).trim().toLocaleLowerCase('id') === 'target 3 fase';
            continue;
        }
        if (node.type !== 'table' || !inPhaseTable) continue;

        const rows = node.children ?? [];
        const headers = cellsOf(rows[0] ?? { type: 'row' }).map((cell) => cell.toLocaleLowerCase('id'));
        const phaseIndex = headers.indexOf('fase');
        const targetIndex = headers.indexOf('target');
        const detailIndex = headers.indexOf('peran');
        if (phaseIndex < 0 || targetIndex < 0) continue;

        for (const row of rows.slice(1)) {
            const cells = cellsOf(row);
            const phase = cells[phaseIndex] ?? '';
            const target = parseRupiah(cells[targetIndex] ?? '');
            if (!/^(?:Phase|Fase)\s+\d+$/i.test(phase) || target <= 0) continue;
            phases.push({ name: phase, target, detail: detailIndex < 0 ? '' : cells[detailIndex] ?? '' });
        }
    }

    return phases;
}

function parseSavingsGoals(savingsSource: string, childGoalSource: string, accountBalances: AccountBalance[]): SavingsGoal[] {
    const emergencySection = markdownSection(savingsSource, '## Emergency Fund');
    const childSection = markdownSection(savingsSource, '## Tabungan Anak');
    const activePhaseNumber = emergencySection.match(/\bdari\s+(?:Phase|Fase)\s+(\d+)/i)?.[1]
        ?? emergencySection.match(/Progress Tracking\s*[—-]\s*Fase\s+(\d+)/i)?.[1]
        ?? null;
    const emergencyPhases = parseEmergencyPhases(emergencySection);
    const activePhase = activePhaseNumber
        ? emergencyPhases.find((phase) => phase.name.match(/\d+/)?.[0] === activePhaseNumber)?.name ?? `Phase ${activePhaseNumber}`
        : emergencyPhases[0]?.name ?? null;
    const emergencyTarget = labeledRupiah(emergencySection, 'Target jangka panjang')
        ?? emergencyPhases.find((phase) => phase.name === activePhase)?.target
        ?? null;
    const emergencyAccountBalance = accountBalances.find((account) => account.account.toLocaleLowerCase('id').includes('emergency fund'))?.balance;
    const emergencyCurrent = emergencyAccountBalance ?? labeledRupiah(emergencySection, 'Kondisi aktual');
    const emergencyAllocation = labeledRupiah(emergencySection, 'Alokasi bulanan');
    const childAllocation = labeledRupiah(childSection, 'Alokasi bulanan');
    const childGold = childSection.match(/^\|+\s*Emas Arci\s*\|[^|]*\|\s*\*{0,2}Rp([\d.]+)\*{0,2}/m);
    const childTarget = childGoalSource.match(/^\|\s*Nominal target\s*\|\s*\*\*Rp([\d.]+)\*\*/m);
    const childDeadline = childGoalSource.match(/^\|\s*Deadline\s*\|\s*\*\*(.+?)\*\*/m);
    const goals: SavingsGoal[] = [];

    if (emergencyTarget !== null || emergencyCurrent !== null) {
        goals.push({
            name: 'Dana darurat',
            current: emergencyCurrent,
            target: emergencyTarget,
            monthlyAllocation: emergencyAllocation,
            deadline: null,
            detail: 'Saldo akun Jago',
            activePhase,
            phases: emergencyPhases,
        });
    }
    if (childTarget) {
        goals.push({
            name: 'Dana Anak',
            current: childGold ? parseRupiah(childGold[1]) : null,
            target: parseRupiah(childTarget[1]),
            monthlyAllocation: childAllocation,
            deadline: childDeadline?.[1] ?? null,
            detail: 'Milestone kerja; saldo kas anak belum diketahui',
            activePhase: null,
            phases: [],
        });
    }

    return goals;
}

async function loadSavingsGoals(accountBalances: AccountBalance[]): Promise<SavingsGoal[]> {
    try {
        const [savingsSource, childGoalSource] = await Promise.all([
            readFile(join(vaultPath, 'assets', 'savings.md'), 'utf8'),
            readFile(join(vaultPath, 'insights', 'dana-anak.md'), 'utf8'),
        ]);
        return parseSavingsGoals(savingsSource, childGoalSource, accountBalances);
    } catch {
        return [];
    }
}

function inferTransactionAccount(description: string): string {
    if (/\((?:cash|tunai)\)|\b(?:kas fisik|uang fisik|tunai)\b/i.test(description)) return 'Kas Fisik';
    if (/\b(?:via|dari)\s+(?:CC\s+BCA|Kartu Kredit(?:\s+BCA)?)\b/i.test(description)) return 'CC BCA';
    const match = description.match(/\b(?:via|dari)\s+(BCA|GoPay|Jago|RDN)\b/i);
    return match?.[1] ?? 'Tidak ditentukan';
}

function flowKindForCategory(category: string): Transaction['flowKind'] {
    if (category === 'Debt Settlement') return 'debt_repayment';
    if (category === 'Financial Allocation') return 'investment';
    return 'consumption';
}

function parseBudget(source: string): BudgetLine[] {
    const tree = parseMarkdown(source);
    for (const node of tree.children ?? []) {
        if (node.type !== 'table') continue;
        const rows = node.children ?? [];
        const headers = cellsOf(rows[0] ?? { type: 'row' }).map((cell) => cell.toLocaleLowerCase('id'));
        const categoryIndex = headers.indexOf('pos');
        const amountIndex = headers.indexOf('jumlah');
        if (categoryIndex < 0 || amountIndex < 0) continue;

        return rows.slice(1).flatMap((row) => {
            const cells = cellsOf(row);
            const category = cells[categoryIndex] ?? '';
            if (!category || category.toLocaleLowerCase('id') === 'salary') return [];
            return [{ category, budget: parseRupiah(cells[amountIndex] ?? '') }];
        });
    }

    return [];
}

function parseTransactions(source: string): Transaction[] {
    const tree = parseMarkdown(source);
    const frontmatter = parseFrontmatter(source);
    let activeSection = '';
    const transactions: Transaction[] = [];

    for (const node of tree.children ?? []) {
        if (node.type === 'heading') {
            activeSection = textOf(node).trim().toLocaleLowerCase('id');
            continue;
        }
        if (node.type !== 'table' || !['pengeluaran', 'pemasukan'].includes(activeSection)) continue;

        const rows = node.children ?? [];
        const headers = cellsOf(rows[0] ?? { type: 'row' }).map((cell) => cell.toLocaleLowerCase('id'));
        const index = (name: string) => headers.indexOf(name);
        const dateIndex = index('tanggal');
        const descriptionIndex = index('deskripsi');
        const amountIndex = index('jumlah');
        const typeIndex = index('tipe');
        const categoryIndex = index('kategori');
        const accountIndex = ['akun/bank', 'akun', 'bank'].map(index).find((column) => column >= 0) ?? -1;
        const tagsIndex = index('tags');
        if ([dateIndex, descriptionIndex, amountIndex, categoryIndex].some((i) => i < 0)) continue;
        if (typeIndex < 0 && !transactionType(frontmatter.type ?? frontmatter.tipe ?? activeSection)) continue;

        for (const row of rows.slice(1)) {
            const cells = cellsOf(row);
            const category = cells[categoryIndex] ?? '';
            const type = typeIndex < 0
                ? transactionType(frontmatter.type ?? frontmatter.tipe ?? activeSection)
                : transactionType(cells[typeIndex] ?? '');
            const amount = parseRupiah(cells[amountIndex] ?? '');
            if (!type || amount <= 0) continue;
            transactions.push({
                date: cells[dateIndex] ?? '',
                description: cells[descriptionIndex] ?? '',
                amount,
                category,
                account: (accountIndex >= 0 ? cells[accountIndex] : '') || frontmatter.account || frontmatter.akun || frontmatter.bank || inferTransactionAccount(cells[descriptionIndex] ?? ''),
                type,
                tags: tagsIndex < 0 ? '' : cells[tagsIndex] ?? '',
                flowKind: flowKindForCategory(category),
            });
        }
    }

    if (transactions.length === 0) {
        const transaction = transactionFromFrontmatter(source);
        if (transaction) transactions.push(transaction);
    }
    return transactions;
}

async function loadAccountBalances(warnings: string[]): Promise<AccountBalance[]> {
    try {
        const source = await readFile(join(vaultPath, 'assets', 'savings.md'), 'utf8');
        const balances = parseAccountBalances(source);
        if (balances.length > 0) return balances;
    } catch {
        // Fall back to standalone account notes if the savings ledger is unavailable.
    }

    try {
        const directory = join(vaultPath, 'accounts');
        const files = (await readdir(directory)).filter((file) => file.endsWith('.md'));
        const sources = await Promise.all(files.map((file) => readFile(join(directory, file), 'utf8')));
        const accounts = sources.flatMap((source) => {
            const account = parseAccountMarkdown(source);
            return account ? [account] : [];
        });
        if (accounts.length > 0) return accounts;
    } catch {
        // No standalone account notes; report the missing ledger below.
    }

    warnings.push('Saldo per akun belum ditemukan di assets/savings.md atau folder accounts.');
    return [];
}

function parseSnapshotDate(value: string): string | null {
    const match = value.match(/(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})/);
    if (!match) return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null;
    const months: Record<string, string> = {
        jan: '01', feb: '02', mar: '03', apr: '04', mei: '05', jun: '06',
        jul: '07', agu: '08', sep: '09', okt: '10', nov: '11', des: '12',
    };
    const month = months[match[2].slice(0, 3).toLocaleLowerCase('id')];
    if (!month) return null;
    return `${match[3]}-${month}-${match[1].padStart(2, '0')}`;
}

function parseAssetHistory(source: string): AssetLiabilitySnapshot[] {
    const tree = parseMarkdown(source);
    const snapshots = new Map<string, Partial<AssetLiabilitySnapshot>>();
    let activeMetric: 'assets' | 'liabilities' | null = null;

    for (const node of tree.children ?? []) {
        if (node.type === 'heading') {
            const heading = textOf(node).trim().toLocaleLowerCase('id');
            activeMetric = heading.startsWith('total aset') ? 'assets' : heading.startsWith('total liabilitas') ? 'liabilities' : null;
            continue;
        }
        if (node.type !== 'table' || !activeMetric) continue;

        const rows = node.children ?? [];
        const headers = cellsOf(rows[0] ?? { type: 'row' }).map((cell) => cell.toLocaleLowerCase('id'));
        const dateIndex = headers.indexOf('tanggal');
        const totalIndex = headers.indexOf('total');
        if (dateIndex < 0 || totalIndex < 0) continue;

        for (const row of rows.slice(1)) {
            const cells = cellsOf(row);
            const date = parseSnapshotDate(cells[dateIndex] ?? '');
            const amountMatch = (cells[totalIndex] ?? '').match(/-?\s*Rp\s*([\d.]+)/i);
            const amount = amountMatch ? parseRupiah(amountMatch[0]) : 0;
            if (!date || amount <= 0) continue;
            const snapshot = snapshots.get(date) ?? { date, month: date.slice(0, 7) };
            snapshot[activeMetric] = amount;
            snapshots.set(date, snapshot);
        }
    }

    return [...snapshots.values()]
        .filter((snapshot): snapshot is AssetLiabilitySnapshot => Boolean(snapshot.date && snapshot.month && snapshot.assets && snapshot.liabilities))
        .sort((a, b) => a.date.localeCompare(b.date));
}

function parseLiabilityLedger(source: string): { active: LiabilityItem[]; settled: string[]; creditCardUsage: CreditCardUsage | null } {
    const active: LiabilityItem[] = [];
    const settled: string[] = [];
    let creditCardUsage: CreditCardUsage | null = null;
    const normalizedSource = source.replace(/\s+(?=##\s)/g, '\n').replace(/\s+-\s+(?=\*\*[\w])/g, '\n- ');
    const sections = normalizedSource.split(/(?=^##\s)/m).filter((section) => /^##\s/.test(section));

    for (const section of sections) {
        const heading = section.match(/^##\s+(?:\d+\.\s*)?(.+)$/m)?.[1]?.trim() ?? '';
        if (!heading || heading.toLocaleLowerCase('id').includes('record lama')) continue;
        const status = section.match(/^\s*-\s*\*\*Status:\*\*\s*(.+)$/m)?.[1]?.trim() ?? '';
        const amountText = section.match(/^\s*-\s*\*\*(?:Sisa Hutang|Sisa Pokok|Sisa):\*\*\s*(.+)$/m)?.[1]
            ?? section.match(/^\s*-\s*\*\*Jumlah:\*\*\s*(.+)$/m)?.[1]
            ?? '';
        const amount = parseRupiah(amountText);
        const originalAmountText = section.match(/^\s*-\s*\*\*Total Pinjaman:\*\*\s*(Rp[\d.]+)/m)?.[1];
        const monthlyPaymentText = section.match(/^\s*-\s*\*\*(?:Jumlah Per Bulan|Cicilan per Bulan):\*\*\s*(.+)$/m)?.[1]
            ?? section.match(/^\s*-\s*\*\*Rencana Cicilan:\*\*\s*(Rp[\d.]+)/m)?.[1];
        const dueDateText = section.match(/^\s*-\s*\*\*Jatuh Tempo:\*\*\s*(.+)$/m)?.[1]?.trim() ?? '';
        const dueDate = dueDateText.match(/\d{4}-\d{2}-\d{2}/)?.[0] ?? parseSnapshotDate(dueDateText);
        const paymentDayText = section.match(/^\s*-\s*\*\*(?:Tanggal Bayar Per Bulan|Tanggal Bayar):\*\*\s*Tanggal\s+(\d{1,2})/m)?.[1];
        const cardLimitText = section.match(/^\s*-\s*\*\*(?:Limit|Credit Limit):\*\*\s*(Rp[\d.]+)/m)?.[1];
        const nextBillText = section.match(/^\s*-\s*\*\*Next Bill[^:]*:\*\*\s*~?\s*(Rp[\d.]+)/m)?.[1];
        const currentCardBalanceText = section.match(/^\s*-\s*\*\*Current Balance:\*\*\s*(Rp[\d.]+)/m)?.[1];
        const availableCreditText = section.match(/^\s*-\s*\*\*Available Credit:\*\*\s*(Rp[\d.]+)/m)?.[1];
        const name = heading.replace(/\s*\([^)]*\)\s*$/, '').trim();
        const isCreditCard = /kartu kredit|\bcc\b/i.test(heading);

        if (isCreditCard && cardLimitText) {
            const limit = parseRupiah(cardLimitText);
            const balance = parseRupiah(nextBillText ?? currentCardBalanceText ?? amountText);
            if (limit > 0) {
                creditCardUsage = {
                    balance,
                    limit,
                    utilizationPercent: Math.round((balance / limit) * 1000) / 10,
                    available: availableCreditText ? parseRupiah(availableCreditText) : Math.max(limit - balance, 0),
                    dueDate,
                };
            }
        }

        if (/lunas/i.test(status) || amount <= 0) {
            if (/lunas/i.test(status)) settled.push(name);
            continue;
        }
        active.push({
            name,
            amount,
            originalAmount: originalAmountText ? parseRupiah(originalAmountText) : null,
            monthlyPayment: monthlyPaymentText ? parseRupiah(monthlyPaymentText) : null,
            dueDate,
            paymentDay: paymentDayText ? Number(paymentDayText) : null,
        });
    }

    const uniqueActive = [...new Map(active.map((liability) => [
        `${liability.name}:${liability.amount}:${liability.dueDate ?? ''}`,
        liability,
    ])).values()];
    return { active: uniqueActive, settled: [...new Set(settled)], creditCardUsage };
}

function dateKey(date: Date): string {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function nextPaymentDate(day: number, now: Date): string {
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    let nextDate = new Date(now.getFullYear(), now.getMonth(), day);
    if (nextDate < today) nextDate = new Date(now.getFullYear(), now.getMonth() + 1, day);
    return dateKey(nextDate);
}

async function loadUpcomingPayments(activeLiabilities: LiabilityItem[], now: Date, warnings: string[]): Promise<UpcomingPayment[]> {
    const todayKey = dateKey(now);
    const payments: UpcomingPayment[] = [];

    try {
        const source = JSON.parse(await readFile(join(vaultPath, 'budgets', 'planned-expenses.json'), 'utf8')) as Record<string, unknown>;
        for (const period of Object.values(source)) {
            if (!period || typeof period !== 'object' || Array.isArray(period)) continue;
            for (const rawPayment of Object.values(period as Record<string, unknown>)) {
                if (!rawPayment || typeof rawPayment !== 'object' || Array.isArray(rawPayment)) continue;
                const payment = rawPayment as Record<string, unknown>;
                if (String(payment.status ?? '').toLocaleLowerCase('id') !== 'planned') continue;
                const dueText = String(payment.due_date ?? '');
                const dueDate = dueText.match(/\d{4}-\d{2}-\d{2}/)?.[0] ?? parseSnapshotDate(dueText);
                const amount = Number(payment.amount);
                if (typeof payment.description !== 'string' || !dueDate || !Number.isFinite(amount) || amount <= 0 || dueDate < todayKey) continue;
                payments.push({
                    name: payment.description,
                    amount,
                    dueDate,
                    source: typeof payment.source_fund === 'string' ? payment.source_fund.toLocaleUpperCase('id') : '',
                });
            }
        }
    } catch {
        warnings.push('Rencana pembayaran tidak terbaca dari budgets/planned-expenses.json.');
    }

    const scheduledKeys = new Set(payments.map((payment) => `${payment.dueDate}:${payment.amount}`));
    for (const liability of activeLiabilities) {
        if (liability.monthlyPayment === null) continue;
        const dueDate = liability.dueDate ?? (liability.paymentDay ? nextPaymentDate(liability.paymentDay, now) : null);
        if (!dueDate || dueDate < todayKey) continue;
        const key = `${dueDate}:${liability.monthlyPayment}`;
        if (scheduledKeys.has(key)) continue;
        scheduledKeys.add(key);
        payments.push({ name: liability.name, amount: liability.monthlyPayment, dueDate, source: 'Utang aktif' });
    }

    return payments.sort((a, b) => a.dueDate.localeCompare(b.dueDate) || a.name.localeCompare(b.name, 'id'));
}

async function loadAssetLiabilityData(warnings: string[], now = new Date()): Promise<{ snapshots: AssetLiabilitySnapshot[]; overview: AssetOverview }> {
    let summary: {
        generated_date?: string;
        assets?: {
            total_verified?: number;
            total_verified_buyback?: number;
            liquid?: { total_liquid?: number };
            non_liquid?: {
                emas_arci_2gr?: { sell_price?: number; source_date?: string | null };
                emas_antam_istri?: { sell_price?: number; source_date?: string | null };
                us_stocks?: { amount_usd?: number; tickers?: string[] };
                indo_stocks?: { amount_idr?: number };
            };
        };
        liabilities?: { total?: number };
        data_freshness?: { liabilities_last_updated?: string | null };
        net_worth?: { sell_price?: number };
    } | null = null;

    try {
        const { stdout } = await execFileAsync('python3', [join(vaultPath, 'scripts', 'generate_asset_summary.py')], {
            env: { ...process.env, FINSIGHT_VAULT_PATH: vaultPath },
            maxBuffer: 1024 * 1024,
            timeout: 10000,
        });
        summary = JSON.parse(stdout);
    } catch {
        try {
            summary = JSON.parse(await readFile(join(vaultPath, 'insights', 'asset-liability-realtime.json'), 'utf8'));
            warnings.push('Snapshot aset/liabilitas memakai JSON terakhir karena generator realtime tidak tersedia.');
        } catch {
            warnings.push('Data snapshot aset/liabilitas belum tersedia.');
        }
    }

    let history: AssetLiabilitySnapshot[] = [];
    try {
        history = parseAssetHistory(await readFile(join(vaultPath, 'insights', 'asset-liability-visual-summary.md'), 'utf8'));
    } catch {
        warnings.push('Riwayat aset/liabilitas tidak ditemukan; grafik hanya memakai snapshot terbaru.');
    }

    const currentDate = summary?.generated_date;
    const currentAssets = summary?.assets?.total_verified;
    const currentLiabilities = summary?.liabilities?.total;
    if (currentDate && Number.isFinite(currentAssets) && Number.isFinite(currentLiabilities)) {
        history.push({
            date: currentDate,
            month: currentDate.slice(0, 7),
            assets: currentAssets as number,
            liabilities: currentLiabilities as number,
        });
    }

    const latestByMonth = new Map<string, AssetLiabilitySnapshot>();
    for (const snapshot of history.sort((a, b) => a.date.localeCompare(b.date))) {
        latestByMonth.set(snapshot.month, snapshot);
    }
    const numberOrNull = (value: number | undefined) => typeof value === 'number' && Number.isFinite(value) ? value : null;
    let liabilityLedger = { active: [] as LiabilityItem[], settled: [] as string[], creditCardUsage: null as CreditCardUsage | null };
    try {
        liabilityLedger = parseLiabilityLedger(await readFile(join(vaultPath, 'liabilities', 'hutang.md'), 'utf8'));
    } catch {
        warnings.push('Rincian hutang aktif tidak terbaca dari liabilities/hutang.md.');
    }
    const upcomingPayments = await loadUpcomingPayments(liabilityLedger.active, now, warnings);
    return {
        snapshots: [...latestByMonth.values()],
        overview: {
            generatedDate: summary?.generated_date ?? null,
            totalAssetsIdr: numberOrNull(summary?.assets?.total_verified),
            totalAssetsBuybackIdr: numberOrNull(summary?.assets?.total_verified_buyback),
            totalLiabilitiesIdr: numberOrNull(summary?.liabilities?.total),
            netWorthSellIdr: numberOrNull(summary?.net_worth?.sell_price),
            liquidIdr: numberOrNull(summary?.assets?.liquid?.total_liquid),
            arciGoldIdr: numberOrNull(summary?.assets?.non_liquid?.emas_arci_2gr?.sell_price),
            arciGoldSourceDate: summary?.assets?.non_liquid?.emas_arci_2gr?.source_date ?? null,
            antamGoldIdr: numberOrNull(summary?.assets?.non_liquid?.emas_antam_istri?.sell_price),
            antamGoldSourceDate: summary?.assets?.non_liquid?.emas_antam_istri?.source_date ?? null,
            liabilitiesUpdatedAt: summary?.data_freshness?.liabilities_last_updated ?? null,
            usStocksUsd: numberOrNull(summary?.assets?.non_liquid?.us_stocks?.amount_usd),
            usStockTickers: summary?.assets?.non_liquid?.us_stocks?.tickers ?? [],
            indoStocksIdr: numberOrNull(summary?.assets?.non_liquid?.indo_stocks?.amount_idr),
            activeLiabilities: liabilityLedger.active,
            settledLiabilities: liabilityLedger.settled,
            creditCardUsage: liabilityLedger.creditCardUsage,
            upcomingPayments,
        },
    };
}

export async function loadFinanceData(now = new Date(), dateRange?: { from: string; to: string }) {
    const warnings: string[] = [];
    let budget: BudgetLine[] = [];
    let transactions: Transaction[] = [];

    try {
        const source = await readFile(join(vaultPath, 'budgets', 'master-budget.md'), 'utf8');
        budget = parseBudget(source);
        if (budget.length === 0) warnings.push('Tabel budget tidak ditemukan atau belum memiliki baris kategori.');
    } catch {
        warnings.push(`Master budget tidak terbaca. Periksa FINSIGHT_VAULT_PATH (${vaultPath}).`);
    }

    try {
        const transactionDirectory = join(vaultPath, 'transactions');
        const files = (await readdir(transactionDirectory))
            .filter((file) => /^\d{4}-\d{2}-\d{2}\.md$/.test(file))
            .sort();
        const sources = await Promise.all(files.map((file) => readFile(join(transactionDirectory, file), 'utf8')));
        transactions = sources.flatMap(parseTransactions);
    } catch {
        warnings.push(`Folder transaksi tidak terbaca. Periksa FINSIGHT_VAULT_PATH (${vaultPath}).`);
    }

    const monthKey = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    const todayKey = `${monthKey}-${String(now.getDate()).padStart(2, '0')}`;
    const allTransactions = [...transactions].sort((a, b) => b.date.localeCompare(a.date));
    const earliestTransactionDate = allTransactions.at(-1)?.date ?? todayKey;
    let rangeFrom = dateRange && isDateKey(dateRange.from) ? dateRange.from : `${monthKey}-01`;
    let rangeTo = dateRange && isDateKey(dateRange.to) ? dateRange.to : todayKey;
    rangeTo = rangeTo > todayKey ? todayKey : rangeTo;
    if (rangeFrom > rangeTo) rangeFrom = rangeTo;
    const requestedMonthCount = (Number(rangeTo.slice(0, 4)) - Number(rangeFrom.slice(0, 4))) * 12
        + Number(rangeTo.slice(5, 7)) - Number(rangeFrom.slice(5, 7)) + 1;
    if (requestedMonthCount > 120) {
        const capStart = new Date(Number(rangeTo.slice(0, 4)), Number(rangeTo.slice(5, 7)) - 120, 1);
        rangeFrom = `${capStart.getFullYear()}-${String(capStart.getMonth() + 1).padStart(2, '0')}-01`;
    }

    const periodTransactions = allTransactions.filter((transaction) => transaction.date >= rangeFrom && transaction.date <= rangeTo);
    const currentMonthTransactions = transactions
        .filter((transaction) => transaction.date.startsWith(monthKey))
        .sort((a, b) => b.date.localeCompare(a.date));
    const spentByCategory = new Map<string, number>();
    for (const transaction of currentMonthTransactions) {
        if (transaction.flowKind !== 'consumption') continue;
        spentByCategory.set(transaction.category, (spentByCategory.get(transaction.category) ?? 0) + transaction.amount);
    }

    const categoryNames = new Set([...budget.map((line) => line.category), ...spentByCategory.keys()]);
    const categoryProgress: CategoryProgress[] = [...categoryNames]
        .filter((category) => !nonConsumptionCategories.has(category))
        .map((category) => {
            const budgetAmount = budget.find((line) => line.category === category)?.budget ?? 0;
            const spent = spentByCategory.get(category) ?? 0;
            return {
                category,
                budget: budgetAmount,
                spent,
                percent: budgetAmount > 0 ? Math.round((spent / budgetAmount) * 100) : 0,
            };
        })
        .filter((line) => line.budget > 0 || line.spent > 0)
        .sort((a, b) => (b.budget > 0 ? b.spent / b.budget : b.spent) - (a.budget > 0 ? a.spent / a.budget : a.spent));

    const monthlyTotals = new Map<string, { inflow: number; outflow: number }>();
    for (const transaction of periodTransactions) {
        const key = transaction.date.slice(0, 7);
        const totals = monthlyTotals.get(key) ?? { inflow: 0, outflow: 0 };
        if (transaction.type === 'income') totals.inflow += transaction.amount;
        else totals.outflow += transaction.amount;
        monthlyTotals.set(key, totals);
    }
    const [startYear, startMonth] = rangeFrom.slice(0, 7).split('-').map(Number);
    const [endYear, endMonth] = rangeTo.slice(0, 7).split('-').map(Number);
    const monthCount = (endYear - startYear) * 12 + endMonth - startMonth + 1;
    const monthlyTrend = Array.from({ length: monthCount }, (_, index) => {
        const date = new Date(startYear, startMonth - 1 + index, 1);
        const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
        const totals = monthlyTotals.get(key) ?? { inflow: 0, outflow: 0 };
        return {
            key,
            label: new Intl.DateTimeFormat('id-ID', { month: 'short', ...(monthCount > 12 ? { year: '2-digit' } : {}) }).format(date),
            inflow: totals.inflow,
            outflow: totals.outflow,
        };
    });

    const monthlySpend = currentMonthTransactions
        .filter((transaction) => transaction.flowKind === 'consumption')
        .reduce((sum, transaction) => sum + transaction.amount, 0);
    const monthlyDebtPayments = currentMonthTransactions
        .filter((transaction) => transaction.flowKind === 'debt_repayment')
        .reduce((sum, transaction) => sum + transaction.amount, 0);
    const monthlyInvestments = currentMonthTransactions
        .filter((transaction) => transaction.flowKind === 'investment')
        .reduce((sum, transaction) => sum + transaction.amount, 0);
    const periodCashIn = periodTransactions
        .filter((transaction) => transaction.type === 'income')
        .reduce((sum, transaction) => sum + transaction.amount, 0);
    const periodCashOut = periodTransactions
        .filter((transaction) => transaction.type === 'expense')
        .reduce((sum, transaction) => sum + transaction.amount, 0);
    const cashOutByCategory = [...periodTransactions.filter((transaction) => transaction.type === 'expense').reduce((totals, transaction) => {
        totals.set(transaction.category, (totals.get(transaction.category) ?? 0) + transaction.amount);
        return totals;
    }, new Map<string, number>())].map(([category, spent]) => ({ category, spent }));
    const monthlyBudget = budget
        .filter((line) => !nonConsumptionCategories.has(line.category))
        .reduce((sum, line) => sum + line.budget, 0);
    const assetLiabilityData = await loadAssetLiabilityData(warnings, now);
    const assetLiabilitySnapshots = assetLiabilityData.snapshots.filter((snapshot) => snapshot.date >= rangeFrom && snapshot.date <= rangeTo);
    const accountBalances = await loadAccountBalances(warnings);
    const savingsGoals = await loadSavingsGoals(accountBalances);

    return {
        budget,
        transactions: periodTransactions,
        allTransactions,
        rangeFrom,
        rangeTo,
        earliestTransactionDate,
        categoryProgress,
        monthlyTrend,
        monthlySpend,
        periodCashIn,
        periodCashOut,
        netCashflow: periodCashIn - periodCashOut,
        accountBalances,
        totalBalance: accountBalances.reduce((sum, account) => sum + account.balance, 0),
        savingsGoals,
        monthlyDebtPayments,
        monthlyInvestments,
        cashOutByCategory,
        monthlyBudget,
        assetLiabilitySnapshots,
        assetOverview: assetLiabilityData.overview,
        monthKey,
        monthLabel: new Intl.DateTimeFormat('id-ID', { month: 'long', year: 'numeric' }).format(now),
        warnings,
    };
}

export function formatRupiah(amount: number): string {
    return new Intl.NumberFormat('id-ID', {
        style: 'currency',
        currency: 'IDR',
        maximumFractionDigits: 0,
    }).format(amount);
}