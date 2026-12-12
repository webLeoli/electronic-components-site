import os
import re

drafts_dir = r"d:\脚本案例\electronic-components-site\docs\blog-drafts"

images_map = {
    "09": {
        "hero": '<img src="/uploads/analog-power-second-sourcing-guide-hero.jpg" alt="Procurement guide for analog and power second-sourcing showing an electronic circuit board with power management ICs." width="1200" height="630" fetchpriority="high" />',
        "body1": '<img src="/uploads/analog-power-ics-comparison-second-source.jpg" alt="Conceptual comparison of two identical power ICs side by side, illustrating second-sourcing alternatives." width="800" height="450" loading="lazy" />',
        "body1_anchor": '## The three tiers of "equivalent"',
        "body2": '<img src="/uploads/electronic-components-tape-and-reel-supply.jpg" alt="Macro view of electronic components packaged in industrial tape and reel ready for mass production." width="800" height="450" loading="lazy" />',
        "body2_anchor": '## Where lifecycle risk actually sits in analog'
    },
    "10": {
        "hero": '<img src="/uploads/ldo-cross-reference-guide-hero.jpg" alt="Macro view of an LDO regulator chip on a blue PCB, illustrating what specifications must match for cross-referencing." width="1200" height="630" fetchpriority="high" />',
        "body1": '<img src="/uploads/ldo-regulator-multimeter-testing-validation.jpg" alt="Engineer testing a surface mount voltage regulator on a PCB with multimeter probes." width="800" height="450" loading="lazy" />',
        "body1_anchor": '## 1. Output capacitor stability — the number one failure',
        "body2": '<img src="/uploads/smd-package-sizes-footprint-comparison.jpg" alt="Top-down view comparing various tiny SMD component packages like SOT-23 and DFN to highlight footprint matching." width="800" height="450" loading="lazy" />',
        "body2_anchor": '## 4. Thermal — arithmetic that does not care about the rating'
    },
    "11": {
        "hero": '<img src="/uploads/dc-dc-regulator-replacement-guide-hero.jpg" alt="A modern replacement DC-DC converter chip ready for placement on a circuit board to replace a discontinued component." width="1200" height="630" fetchpriority="high" />',
        "body1": '<img src="/uploads/discontinued-eol-electronic-component-warning.jpg" alt="An older obsolete electronic chip bathed in red warning light symbolizing EOL (End-of-Life)." width="800" height="450" loading="lazy" />',
        "body1_anchor": '## Step 1: Establish what the original actually is',
        "body2": '<img src="/uploads/engineer-placing-smd-replacement-component.jpg" alt="Engineer using precision tweezers to place a new SMD replacement component onto a green PCB." width="800" height="450" loading="lazy" />',
        "body2_anchor": '## Step 4: Loop stability with capacitors you can actually buy'
    }
}

for filename in os.listdir(drafts_dir):
    if not filename.endswith(".md"):
        continue
    
    prefix = filename[:2]
    if prefix not in images_map:
        continue
        
    filepath = os.path.join(drafts_dir, filename)
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Extract YAML metadata
    match = re.search(r'## DB import metadata\s+```yaml\s+(.*?)\s+```', content, re.DOTALL)
    if not match:
        print(f"No metadata found for {filename}")
        continue
        
    yaml_content = match.group(1).strip()
    
    # Remove metadata block from bottom
    content = re.sub(r'---*\s*## DB import metadata\s+```yaml.*?```\s*', '', content, flags=re.DOTALL)
    
    # Prepend standard frontmatter
    new_content = f"---\n{yaml_content}\n---\n\n" + content.lstrip()
    
    # Insert Hero image
    cfg = images_map[prefix]
    # Find the first H1 and its related meta block (if any), then insert hero
    # Usually it's after the `---` after the title/topics
    
    parts = new_content.split('---\n\n', 2) # First is frontmatter, second is the header block with title/author, third is body
    if len(parts) >= 3:
        header_block = parts[1]
        body = parts[2]
        new_content = f"{parts[0]}---\n\n{header_block}---\n\n{cfg['hero']}\n\n{body}"
    else:
        # fallback
        new_content = new_content.replace('\n\n', f'\n\n{cfg["hero"]}\n\n', 1)
        
    # Insert body 1
    new_content = new_content.replace(cfg['body1_anchor'], f"{cfg['body1_anchor']}\n\n{cfg['body1']}")
    
    # Insert body 2
    new_content = new_content.replace(cfg['body2_anchor'], f"{cfg['body2_anchor']}\n\n{cfg['body2']}")
    
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(new_content)
    
    print(f"Processed {filename}")
