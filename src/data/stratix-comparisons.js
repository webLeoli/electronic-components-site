export const comparisons = [
  { original: '5SGXEA7H1F35C1', alternate: '5SGXEA7H1F35C1G', notice: '2009', page: 22, packageCode: 'F35', pins: 1152, grade: 'C1' },
  { original: '5SGXEA3K2F35C1N', alternate: '5SGXEA3K2F35C1G', notice: '2007', page: 40, packageCode: 'F35', pins: 1152, grade: 'C1' },
  { original: '5SGXMA5N3F40C4N', alternate: '5SGXMA5N3F40C4G', notice: '2007', page: 31, packageCode: 'F40', pins: 1517, grade: 'C4' },
  { original: '5SGXEA4K3F35C2LN', alternate: '5SGXEA4K3F35C2LG', notice: '2007', page: 54, packageCode: 'F35', pins: 1152, grade: 'C2L', variant: 'GX' },
  { original: '5SGSMD5K2F40I2N', alternate: '5SGSMD5K2F40I2G', notice: '2007', page: 23, packageCode: 'F40', pins: 1517, grade: 'I2', variant: 'GS' },
  { original: '5SGXMBBR3H43I4N', alternate: '5SGXMBBR3H43I4G', notice: '2007', page: 46, packageCode: 'H43', pins: 1760, grade: 'I4', variant: 'GX' },
  { original: '5SGXMB6R2F40I3N', alternate: '5SGXMB6R2F40I3G', notice: '2007', page: 33, packageCode: 'F40', pins: 1517, grade: 'I3', variant: 'GX' },
  { original: '5SGXMA9K1H40C2LN', alternate: '5SGXMA9K1H40C2LG', notice: '2007', page: 59, packageCode: 'H40', pins: 1517, grade: 'C2L', variant: 'GX' },
  { original: '5SGXMA3H3F35I4N', alternate: '5SGXMA3H3F35I4G', notice: '2007', page: 30, packageCode: 'F35', pins: 1152, grade: 'I4', variant: 'GX' },
  { original: '5SEEBH40I3LN', alternate: '5SEEBH40I3LG', notice: '2007', page: 19, packageCode: 'H40', pins: 1517, grade: 'I3L', variant: 'E' },
  { original: '5SGSMD8N3F45I3LN', alternate: '5SGSMD8N3F45I3LG', notice: '2007', page: 28, packageCode: 'F45', pins: 1932, grade: 'I3L', variant: 'GS' },
  { original: '5SEE9H40I3L', alternate: '5SEE9H40I3LG', notice: '2009', page: 17, packageCode: 'H40', pins: 1517, grade: 'I3L', variant: 'E' },
  { original: '5SGSMD6N2F45C2LN', alternate: '5SGSMD6N2F45C2LG', notice: '2007', page: 28, packageCode: 'F45', pins: 1932, grade: 'C2L', variant: 'GS' },
  { original: '5SEEBH40I2LN', alternate: '5SEEBH40I2LG', notice: '2007', page: 19, packageCode: 'H40', pins: 1517, grade: 'I2L', variant: 'E' },
  { original: '5SGSMD4K3F40I3LN', alternate: '5SGSMD4K3F40I3LG', notice: '2007', page: 27, packageCode: 'F40', pins: 1517, grade: 'I3L', variant: 'GS' },
  { original: '5SEE9H40I2L', alternate: '5SEE9H40I2LG', notice: '2009', page: 17, packageCode: 'H40', pins: 1517, grade: 'I2L', variant: 'E' },
  { original: '5SGSMD3H3F35I3LN', alternate: '5SGSMD3H3F35I3LG', notice: '2007', page: 27, packageCode: 'F35', pins: 1152, grade: 'I3L', variant: 'GS' },
  { original: '5SEEBH40C2LN', alternate: '5SEEBH40C2LG', notice: '2007', page: 19, packageCode: 'H40', pins: 1517, grade: 'C2L', variant: 'E' },
  { original: '5SGXMABN2F45I2N', alternate: '5SGXMABN2F45I2G', notice: '2007', page: 44, packageCode: 'F45', pins: 1932, grade: 'I2', variant: 'GX' },
  { original: '5SGSMD8N2F45C2L', alternate: '5SGSMD8N2F45C2LG', notice: '2009', page: 19, packageCode: 'F45', pins: 1932, grade: 'C2L', variant: 'GS' },
  { original: '5SEE9H40C2L', alternate: '5SEE9H40C2LG', notice: '2009', page: 17, packageCode: 'H40', pins: 1517, grade: 'C2L', variant: 'E' },
  { original: '5SGXMA7N3F45C4N', alternate: '5SGXMA7N3F45C4G', notice: '2007', page: 33, packageCode: 'F45', pins: 1932, grade: 'C4', variant: 'GX' },
  { original: '5SGSMD5K3F40I4N', alternate: '5SGSMD5K3F40I4G', notice: '2007', page: 20, packageCode: 'F40', pins: 1517, grade: 'I4', variant: 'GS' },
].map(pair => ({ ...pair, slug: (pair.original + '-vs-' + pair.alternate).toLowerCase() }));

export function findComparison(part, manufacturer) {
  if (!['altera', 'intel'].includes(manufacturer?.toLowerCase())) return;
  return comparisons.find(pair => pair.original === part || pair.alternate === part);
}
