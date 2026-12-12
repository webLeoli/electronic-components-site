import os
import re

drafts_dir = r"d:\脚本案例\electronic-components-site\docs\blog-drafts"

images_map = {
    "12": {
        "hero": '<img src="/uploads/supervisor-reset-ic-selection-guide-hero.jpg" alt="Macro photography of a small 3-pin supervisor reset IC on a PCB located right next to a large processor chip." width="1200" height="630" fetchpriority="high" />',
        "body1": '<img src="/uploads/supervisor-timing-diagram.jpg" alt="Stylized oscilloscope screen showing a voltage rail rising smoothly and a logic reset signal releasing after a clear time delay." width="800" height="450" loading="lazy" />',
        "body1_anchor": '## Key takeaways',
        "body2": '<img src="/uploads/watchdog-timer-concept-reset.jpg" alt="Conceptual graphic of a hardware watchdog timer IC resetting a microcontroller." width="800" height="450" loading="lazy" />',
        "body2_anchor": '## DB import metadata' # fallback, wait, let's just use empty string and find a better anchor inside script
    }
}

for filename in os.listdir(drafts_dir):
    if not filename.endswith(".md"):
        continue
    
    filepath = os.path.join(drafts_dir, filename)
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if already processed (has frontmatter at top)
    if content.startswith('---') and 'DB import metadata' not in content:
        continue

    # Extract YAML metadata
    match = re.search(r'## DB import metadata\s+```yaml\s+(.*?)\s+```', content, re.DOTALL)
    if not match:
        continue
        
    yaml_content = match.group(1).strip()
    
    # Remove metadata block from bottom
    content = re.sub(r'---*\s*## DB import metadata\s+```yaml.*?```\s*', '', content, flags=re.DOTALL)
    
    # Prepend standard frontmatter
    new_content = f"---\n{yaml_content}\n---\n\n" + content.lstrip()
    
    prefix = filename[:2]
    if prefix in images_map:
        cfg = images_map[prefix]
        
        # Insert Hero image
        parts = new_content.split('---\n\n', 2)
        if len(parts) >= 3:
            header_block = parts[1]
            body = parts[2]
            new_content = f"{parts[0]}---\n\n{header_block}---\n\n{cfg['hero']}\n\n{body}"
            
        # Insert body 1
        new_content = new_content.replace(cfg['body1_anchor'], f"{cfg['body1_anchor']}\n\n{cfg['body1']}")
        
        # Insert body 2 (Find a good place, e.g., the last H2 or just replace a known string)
        if prefix == "12":
            # For article 12, there's likely a section about Watchdog. Let's find "watchdog"
            new_content = new_content.replace('- Watchdog behaviour', f"{cfg['body2']}\n\n- Watchdog behaviour")

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(new_content)
    
    print(f"Processed {filename}")
