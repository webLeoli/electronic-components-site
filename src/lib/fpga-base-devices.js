import FPGA_BASE_DEVICES from '../data/fpga-base-devices.js';
import { basePartSlug, extractFpgaBasePart } from './fpga-part-decode.js';

const BY_SLUG = new Map(FPGA_BASE_DEVICES.map(device => [device.slug, device]));

export function getAllBaseDevices() {
  return FPGA_BASE_DEVICES;
}

export function getBaseDeviceBySlug(slug) {
  const key = String(slug || '').trim().toLowerCase();
  return BY_SLUG.get(key) || null;
}

export function getBaseDeviceForPart(partNumber) {
  const basePart = extractFpgaBasePart(partNumber);
  if (!basePart) return null;
  return BY_SLUG.get(basePartSlug(basePart)) || null;
}

export function getBaseDevicesBySeries(seriesSlug, limit = 24) {
  if (!seriesSlug) return [];
  return FPGA_BASE_DEVICES
    .filter(device => device.seriesSlug === seriesSlug)
    .slice(0, limit);
}

export function getSiblingBaseDevices(device, limit = 10) {
  if (!device) return [];
  const sameFamily = FPGA_BASE_DEVICES.filter(
    item => item.slug !== device.slug && item.family === device.family
  );
  if (sameFamily.length >= limit) return sameFamily.slice(0, limit);
  const sameSeries = device.seriesSlug
    ? FPGA_BASE_DEVICES.filter(
        item => item.slug !== device.slug && item.seriesSlug === device.seriesSlug && item.family !== device.family
      )
    : [];
  return [...sameFamily, ...sameSeries].slice(0, limit);
}
