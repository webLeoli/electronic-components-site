/**
 * Replace generated category metadata that names distributors or makes
 * operational promises which cannot be kept current in static SEO copy.
 *
 * Usage:
 *   node scripts/repair-category-seo.mjs          # dry run (default)
 *   node scripts/repair-category-seo.mjs --apply  # write changes
 */
import 'dotenv/config';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const APPLY = process.argv.includes('--apply');

const BAD_TITLE = /Rochester|Flip Electronics|Micross|Waldom|Prolabs|NTE Electronics|\|\s*FPGACenter$/i;
const BAD_DESCRIPTION = /Rochester|Flip Electronics|Micross|Waldom|Prolabs|NTE Electronics|stocks|stocked|in-stock|same-day dispatch|No MOQ|IDEA-1010|worldwide delivery|fast global shipping|Volume pricing|part numbers available/i;

function buildTitle(name) {
  // The root metadata template appends " | FPGACenter" at render time.
  return name;
}

function buildDescription(name) {
  return `Browse ${name} by manufacturer, lifecycle, stock and price. Compare active, obsolete and hard-to-find parts at FPGACenter.`;
}

function isBlank(value) {
  return !value || !value.trim();
}

async function run() {
  const categories = await prisma.category.findMany({
    orderBy: { id: 'asc' },
    select: { id: true, slug: true, name: true, seoTitle: true, seoDesc: true },
  });

  const plans = categories.map(category => {
    const fixTitle = isBlank(category.seoTitle) || BAD_TITLE.test(category.seoTitle);
    const fixDescription = isBlank(category.seoDesc) || BAD_DESCRIPTION.test(category.seoDesc);
    return {
      ...category,
      fixTitle,
      fixDescription,
      title: fixTitle ? buildTitle(category.name) : category.seoTitle,
      description: fixDescription ? buildDescription(category.name) : category.seoDesc,
    };
  }).filter(plan => plan.fixTitle || plan.fixDescription);

  const finalRows = categories.map(category => {
    const plan = plans.find(item => item.id === category.id);
    return {
      slug: category.slug,
      title: plan?.title ?? category.seoTitle,
      description: plan?.description ?? category.seoDesc,
    };
  });

  const duplicateValues = (field) => {
    const counts = new Map();
    for (const row of finalRows) counts.set(row[field], (counts.get(row[field]) || 0) + 1);
    return [...counts].filter(([, count]) => count > 1);
  };

  const invalid = finalRows.filter(row =>
    isBlank(row.title) || isBlank(row.description) ||
    row.title.length > 60 || row.description.length > 160
  );
  const duplicateTitles = duplicateValues('title');
  const duplicateDescriptions = duplicateValues('description');

  console.log(`Mode: ${APPLY ? 'APPLY' : 'DRY RUN'}`);
  console.log(`Categories: ${categories.length}`);
  console.log(`Titles to repair: ${plans.filter(plan => plan.fixTitle).length}`);
  console.log(`Descriptions to repair: ${plans.filter(plan => plan.fixDescription).length}`);
  console.log(`Max final title: ${Math.max(...finalRows.map(row => row.title.length))}`);
  console.log(`Max final description: ${Math.max(...finalRows.map(row => row.description.length))}`);

  if (invalid.length || duplicateTitles.length || duplicateDescriptions.length) {
    console.error('Refusing to write invalid or duplicate metadata.');
    if (invalid.length) console.error('Invalid:', invalid.slice(0, 10));
    if (duplicateTitles.length) console.error('Duplicate titles:', duplicateTitles);
    if (duplicateDescriptions.length) console.error('Duplicate descriptions:', duplicateDescriptions);
    process.exitCode = 1;
    return;
  }

  for (const plan of plans.slice(0, 20)) {
    console.log(`  ${plan.slug}: ${plan.fixTitle ? 'title ' : ''}${plan.fixDescription ? 'description' : ''}`);
  }
  if (plans.length > 20) console.log(`  ... ${plans.length - 20} more`);

  if (!APPLY) {
    console.log('DRY RUN: nothing written.');
    return;
  }

  await prisma.$transaction(
    plans.map(plan => prisma.category.update({
      where: { id: plan.id },
      data: {
        ...(plan.fixTitle ? { seoTitle: plan.title } : {}),
        ...(plan.fixDescription ? { seoDesc: plan.description } : {}),
      },
    })),
  );
  console.log(`Updated ${plans.length} categories.`);
}

run()
  .catch(error => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(() => prisma.$disconnect());
