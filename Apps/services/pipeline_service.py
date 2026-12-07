from Apps.config import Config
from Apps.services.io_service import IOService
from Apps.models_journal import PulsusInputStr, PulsusOutputStr, LocalPipelineRequest
from Apps.language_fonts import LatexLanguageConfig
from Apps.library_import import *
from Apps.library_import import pathOfPathLib



class PipelineService:
    """
    Handles the complete pipeline for journal processing and PDF generation.
    """

    gemClient, GroqClient, CORE_API_KEY = Config.init_clients()

    @staticmethod
    async def process_journal(journal: PulsusInputStr):
        """
        Full journal pipeline:
        1. Save input
        2. Generate content using Gemini
        3. Parse + clean content
        4. Generate PDF & HTML
        5. Return JSON status
        """
        if PipelineService.gemClient is None:
            raise HTTPException(
                status_code=400,
                detail="Gemini API key (gemAPI1) is not configured. Use /pipeline/generate-local for no-API-key PDF generation.",
            )

        # ---------- Step 1: Store input ----------
        IOService.INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        data = IOService.fetchInputData()
        journal.id = journal.id.strip()
        journal.author = journal.author.strip()
        if journal.id in data:
            raise HTTPException(status_code=400, detail="Journal ID already exists.")
        data[journal.id] = journal.model_dump(exclude=["id"])
        print("Step 1 : Save journal input ✔")

        # ---------- Step 2: Build LLM Prompt ----------
        prompt = PipelineService._build_prompt(journal)
        print("Step 2 : Created universal prompt ✔")

        # ---------- Step 3: Ask Gemini ----------
        # gem_summary = PipelineService._ask_gemini_with_retries(prompt)
        # print("Step 3 : Gemini response received ✔")

        # ---------- Step 3,4: Meta data Parse LLM JSON ----------
        content_data = PipelineService._parse_gemini_response(prompt)
        print("Step 3,4 : Generation with Parsing the structured JSON ✔")

        # ---------- Step 5: Create title, abstract, summary ----------
        processed_sections = PipelineService._process_sections(content_data)
        processed_sections = PipelineService._normalize_content_structure(
            processed_sections
        )
        print("Step 5 : Generated summary/introduction/description ✔")

        gem_title = PipelineService._generate_title(
            processed_sections["content"]["summary"], journal
        )
        if gem_title[-1] == ".":
            gem_title = gem_title[:-1]

        print("Step 6 : Generated title ✔")

        # ---------- Step 6: Save structured data ----------
        final_output = PipelineService._build_final_output(
            journal, gem_title, content_data, processed_sections["content"]
        )
        IOService.saveInputData(data)
        output_data = IOService.fetchOutputData()
        pulsus_output_instance = PulsusOutputStr(**final_output[journal.id])
        output_data[journal.id] = pulsus_output_instance.model_dump()

        IOService.saveOutputData(output_data)
        print("Step 7 : Saved output data ✔")

        # ---------- Step 7: Generate files ----------
        PipelineService._generate_html_and_pdf(journal, output_data)
        print("Step 11 : Generated HTML and PDF ✔")

        # ---------- Step 8: Return success ----------
        return JSONResponse(
            status_code=200,
            content={
                "Status": f"Data added and files generated successfully in PDFStorePulsus/{journal.id}/ ✔."
            },
        )

    @staticmethod
    async def process_local_journal(payload: LocalPipelineRequest):
        """
        Generate journal HTML and PDF from pre-generated content without any API keys.
        """
        journal = payload.journal
        IOService.INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        data = IOService.fetchInputData()
        journal.id = journal.id.strip()
        journal.author = journal.author.strip()

        if journal.id in data and not payload.overwrite:
            raise HTTPException(status_code=400, detail="Journal ID already exists.")

        data[journal.id] = journal.model_dump(exclude=["id"])

        keywords_str = (
            ", ".join(payload.keywords)
            if isinstance(payload.keywords, list)
            else payload.keywords
        )

        gem_info = {
            "abstract": payload.abstract,
            "keywords": keywords_str,
            "introduction": payload.introduction,
            "description": payload.description,
            "discussion": payload.discussion or "",
            "summary": payload.summary,
        }
        content_data = {"content": payload.content}

        final_output = PipelineService._build_final_output(
            journal, payload.title.rstrip("."), content_data, gem_info
        )

        IOService.saveInputData(data)
        output_data = IOService.fetchOutputData()
        pulsus_output_instance = PulsusOutputStr(**final_output[journal.id])
        output_data[journal.id] = pulsus_output_instance.model_dump()
        IOService.saveOutputData(output_data)

        PipelineService._generate_html_and_pdf(journal, output_data)

        return JSONResponse(
            status_code=200,
            content={
                "Status": f"Files generated locally without API keys in Apps/DB/PDFStorePulsus/{journal.id}/",
                "pdf_file": f"Apps/DB/PDFStorePulsus/{journal.id}/{journal.id}.pdf",
                "html_file": f"Apps/DB/PDFStorePulsus/{journal.id}/{journal.id}.html",
            },
        )

    # =====================================================================================================================================
    # Internal helper methods
    # =====================================================================================================================================

    @staticmethod
    def _build_prompt(journal: PulsusInputStr) -> str:
        return f"""
        You are provided by a topic:
        topic : "{journal.topic}"
        journal name: "{journal.journalName}"
        department: "{journal.authorsDepartment}" ignore the university name if mentioned. use the department name only as reference.
        ...
        IMPORTANT: Generate a structured output for the given topic containing subContent (a concise summary of the article’s key insights), references (complete citation-style entries), and all remaining required fields. All references must be authentic, peer-reviewed journal articles published within the last five years, each with at least three legitimate authors. Use only reputable journals indexed in PubMed, Scopus, or Web of Science. Every reference must include authors, year, title, journal name, volume, issue, page range, DOI, and a working URL that leads to the real article. Do not create or fabricate any data, authors, journals, DOIs, or links.
        
        
        The final structure should look like:
        "content": {{
        "C001": {{
            "subContent": "...",
            "references": "", # leave this empty; the backend will generate this string using citeAuthorFormat
            "title": "...",
            "journalShortName": "...",
            "authors": ["...", "...", "..."], #only three authors name (full name)
            "published": "...",
            "pageRangeOrNumber": "...", #the page range or the page number, that is it.
            "volume": "...",
            "issues": "...",
            "DOI": "...",
            "url": "...", # pubmed link of the journal
            "parentLink": "..." # the perticular article link
        }}, # give me exact 10 References(..., C009, C010)
        ...
        }}


        Focus on creating references from title, authors, year, and DOI.
        the most important thing, and the whole data will be copied out and used so give me clean information only the structured data no other thing not even a symbol or dot.
        note: Write like a confident, clear thinking human speaking to another smart human.
            Avoid robotic phrases like 'in today's fast-paced world', 'leveraging synergies', or
            furthermore.
            Skip unnecessary dashes (-), quotation marks (''), and corporate buzzwords like 'cutting-edge', 'robust', or 'seamless experience. No AI tone. No fluff. No filler.
            Use natural transitions like 'here's the thing', 'let's break it down; or 'what this really means is' Keep sentences varied in length and rhythm, like how real people speak or write. Prioritize clarity, personality, and usefulness.
            Every sentence should feel intentional, not generated
        IMPORTANT: Your response must be ONLY a valid JSON object with no additional text, 
            explanations, or markdown formatting. Do not include any text before or after the JSON.
            ...
        """

    @staticmethod
    def _ask_gemini_with_retries(prompt: str, retries: int = 10) -> str:
        for attempt in range(retries):
            try:
                response = PipelineService.gemClient.models.generate_content(
                    model="gemini-2.5-flash-lite",
                    contents=prompt
                )
                return response.text
            except Exception as e:
                print(f"Gemini attempt {attempt + 1} failed: {e}")
                time.sleep(3)
                if attempt == retries - 1:
                    raise HTTPException(status_code=500, detail=str(e))

    @staticmethod
    def _parse_gemini_response(prompt: str, retries: int = 10) -> dict:
        """
        Generate Gemini response and parse JSON.
        If parsing fails, retry up to `retries` times by regenerating Gemini output.
        """
        attempt = 0
        while attempt < retries:
            gem_response = PipelineService._ask_gemini_with_retries(prompt)

            try:
                raw_json = IOService.extract_json_from_markdown(gem_response)
                return json.loads(raw_json)

            except json.JSONDecodeError as e:
                attempt += 1
                print(f"JSON parsing failed (attempt {attempt}/{retries}): {e}")
                if attempt >= retries:
                    raise HTTPException(
                        status_code=500,
                        detail=f"Failed to parse Gemini JSON after {retries} attempts: {e}",
                    )
                print("Retrying Gemini generation...")
                time.sleep(2)

    @staticmethod
    def _normalize_content_structure(parsed_json: dict) -> dict:
        """
        Normalize Gemini response structure.
        Ensures the output always follows:
        {"content": {...}} format.
        """
        if "content" in parsed_json:
            return parsed_json  # already correct format

        # If flat, wrap it inside 'content'
        return {"content": parsed_json}

    @staticmethod
    def _process_sections(content_data: dict) -> dict:
        prompt = f"""
            You are given the following data: {content_data}
            You are also provided with reference details in the format: "C001", "C002", etc., where each reference contains full bibliographic information.

            Your task is to process this data and generate structured content in JSON format. Follow these instructions carefully:

            1. Output Structure
            Produce only a valid JSON object with the following keys:

            "content": {{
                "introduction": "...",
                "description": "...",
                "summary": "...", # Dont add any citations here
                "abstract": "...",
                "discussion": "...",
                "keywords": "..."
            }}

            - All sections must be filled.
            - Remove all special characters, escape sequences, and formatting symbols from the text.
            - Keep only brackets, commas, periods, and characters necessary for JSON and citation markers.

            2. Section Requirements

            Introduction
            - Word count: 500–700.
            - Include sequential citation markers from the references: "C001" → [1], "C002" → [2], and so on.
            - The Introduction must contain exactly 10 paragraphs, each corresponding to one reference.
            - The citation marker must be placed at the end of the paragraph, immediately before the period, followed by two line breaks(\n).

            Description
            - Word count: 500–700.
            - Include sequential citation markers from the references: "C001" → [1], "C002" → [2], and so on.
            - The Description must also contain exactly 10 paragraphs, each corresponding to one reference.
            - The citation marker must be placed at the end of the paragraph, immediately before the period, followed by two line breaks(\n).

            Summary
            - Word count: 150–300.
            - Do not include citations (Strictly).
            - Focus on key points from the content in a concise manner.

            Abstract
            - Word count: 90–100.
            - Provide a brief summary of the content.
            - No citations required.

            Discussion
            - Word count: 200–400.
            - Include analysis, implications, or commentary derived from the content.
            - Citation markers can be included in ascending order, one per paragraph, placed at the end and before the period.

            Keywords
            - Extract 5–10 keywords directly from the content.
            - Keywords should be in Title Case and separated by semi-colon(;).

            3. Writing Style
            - Formal academic tone.
            - Clear, concise sentences.
            - Avoid corporate buzzwords, filler, or AI-sounding phrases.
            - Use natural transitions and sentence variation.

            4. JSON Output Rules
            - Only return the JSON object.
            - No introductory phrases, explanations, or meta-commentary.
            - Ensure all text is clean and compliant with JSON formatting.
            """
        parsed = PipelineService._parse_gemini_response(prompt)
        normalized = PipelineService._normalize_content_structure(parsed)
        return normalized

    @staticmethod
    def _adjust_content_length(sections: dict, deficit: int, surplus: int) -> dict:
        """
        Use Gemini to expand or compress content sections based on page count deficit or surplus.
        Only modifies introduction, description, and discussion to preserve abstract/summary limits.
        """
        if deficit > 0:
            action = f"EXPAND the text by adding deeper scientific context, elaborating on concepts, and adding relevant details. Increase the total length by approximately {deficit * 400} words."
        else:
            action = f"CONDENSE the text by removing redundant sentences, overly verbose phrases, and non-essential fluff while preserving core meaning. Reduce the total length by approximately {surplus * 400} words."

        prompt = f"""
        You are provided with three sections of an academic medical article: Introduction, Description, and Discussion.
        Your task is to {action}

        Current Introduction:
        {sections.get('introduction', '')}

        Current Description:
        {sections.get('description', '')}

        Current Discussion:
        {sections.get('discussion', '')}

        CRITICAL INSTRUCTIONS:
        1. Maintain the exact same citation markers (e.g., [1], [2]) that are currently in the text. Do not remove them or change their numbers.
        2. Keep the academic, formal tone.
        3. Do not include any meta-commentary.
        4. Produce ONLY a valid JSON object with the following keys, containing the newly rewritten text:
           {{
               "introduction": "...",
               "description": "...",
               "discussion": "..."
           }}
        """
        
        parsed = PipelineService._parse_gemini_response(prompt)
        
        # Ensure we don't accidentally wipe out content if LLM fails to return a key
        result = {}
        # Handle cases where LLM might wrap in "content"
        data_source = parsed.get("content", parsed)
        
        for key in ["introduction", "description", "discussion"]:
            result[key] = data_source.get(key, sections.get(key, ""))
            
        return result


    @staticmethod
    def _generate_title(summary: str, journal: PulsusInputStr) -> str:
        """Generate title via Gemini."""
        prompt = f"""
        Generate a 5-7 word title based on this summary: {summary}
        
        IMPORTANT: Respond with ONLY the title. The title should be in title case, all articles and joining words should be in lower case (Example: The Financial Literacy: Crucial for Outcomes and Resilience). No additional text, explanations, or formatting.
        """
        response = PipelineService._ask_gemini_with_retries(prompt)

        if journal.brandName == "alliedAcademy.tex":
            storeTempTitle = response.split(": ")
            if len(storeTempTitle) != 1:
                count = 0
                for i in storeTempTitle:
                    storeTempTitle[count] = i.capitalize()
                    count += 1
                response = ": ".join(storeTempTitle)
            else:
                response = response.capitalize()
            storeTempTitle = None

        return response.strip()

    # =======================
    # AUTHOR FORMAT UTILITIES
    # =======================

    @staticmethod
    def _format_author_name(full_name: str) -> str:
        """
        'Swarupa N. Kulkarni' → 'Swarupa NK'
        """
        parts = full_name.replace(".", "").split()
        if not parts:
            return ""
        if len(parts) == 1:
            return parts[0]

        first = parts[0]
        initials = "".join(p[0] for p in parts[1:])
        return f"{first} {initials}"

    @staticmethod
    def _format_authors_list(author_list: list[str]) -> str:
        formatted = [
            PipelineService._format_author_name(a)
            for a in author_list
            if isinstance(a, str) and a.strip()
        ]
        if len(formatted) > 5:
            return ", ".join(formatted[:5]) + ", et al."
        return ", ".join(formatted)

    @staticmethod
    def _format_citation_author_name(full_name: str) -> str:
        parts = full_name.replace(".", "").split()
        if len(parts) == 1:
            return parts[0]
        
        surname = parts[-1]
        given_names = parts[:-1]
        initials = "".join(p[0].upper() for p in given_names)
        return f"{surname} {initials}"

    @staticmethod
    def _format_citation_author(author_str: str) -> str:
        if not author_str:
            return ""
        authors = [a.strip() for a in author_str.split(",") if a.strip()]
        formatted_authors = [PipelineService._format_citation_author_name(a) for a in authors]
        if len(formatted_authors) > 5:
            return ", ".join(formatted_authors[:5]) + ", et al."
        return ", ".join(formatted_authors)

    @staticmethod
    def _build_final_output(journal, gem_title, content_data, gem_info):
        """
        Stores:
          - authors_full  (full names)
          - authors_short (initials format)
          - RAW reference fields (title, year, journal, etc.)

        Reference string is NOT generated here.
        Each LaTeX brand template will format its own version.
        """

        processed_content = {}

        # ----------------------------------------------------
        #  Process content items (C001, C002, ...)
        # ----------------------------------------------------
        # Process each reference C001, C002...

        for key, item in content_data.get("content", {}).items():
            if not isinstance(item, dict):
                continue

            full_authors_list = item.get("authors", [])
            if isinstance(full_authors_list, str):
                full_authors_list = [full_authors_list]
            authors_full = ", ".join(full_authors_list) + "."
            authors_short = PipelineService._format_authors_list(full_authors_list)

            processed_content[key] = {
                "title": item.get("title", ""),
                "journalShortName": item.get("journalShortName", ""),
                "authors_full": authors_full,
                "authors_short": authors_short,
                "published": item.get("published", ""),
                "pageRangeOrNumber": item.get("pageRangeOrNumber", ""),
                "volume": item.get("volume", ""),
                "issues": item.get("issues", ""),
                "DOI": item.get("DOI", ""),
                "url": item.get("url", ""),
                "parentLink": item.get("parentLink", ""),
                "subContent": item.get("subContent", ""),
            }

        output = {
            journal.id: {
                "title": gem_title,
                "journalName": journal.journalName,
                "shortJournalName": journal.shortJournalName,
                "type": journal.type,
                "author": journal.author,
                "author_citation": PipelineService._format_citation_author(journal.author),
                "email": journal.email,
                "brandName": journal.brandName,
                "authorsDepartment": journal.authorsDepartment,
                "journalYearVolumeIssue": f"{journal.shortJournalName}, Volume {journal.volume}:{journal.issues}, {journal.published.split('-')[-1]}",
                "introduction": gem_info["introduction"],
                "description": gem_info["description"],
                "abstract": gem_info["abstract"],
                "discussion": gem_info["discussion"],
                "keywords": gem_info["keywords"],
                # 🔥 Use processed content here
                "content": processed_content,
                "doi": journal.doi,
                "received": journal.received,
                "editorAssigned": journal.editorAssigned,
                "reviewed": journal.reviewed,
                "revised": journal.revised,
                "published": journal.published,
                "year": int(journal.published.split("-")[-1]),
                "month": str(journal.published.split("-")[1]),
                "manuscriptNo": journal.manuscriptNo,
                "QCNo": (
                    f"Q-{journal.manuscriptNo.split('-')[-1]}"
                    if journal.brandName == "hilaris.tex"
                    else journal.manuscriptNo
                ),
                "preQCNo": (
                    f"P-{journal.manuscriptNo.split('-')[-1]}"
                    if journal.brandName == "hilaris.tex"
                    else journal.manuscriptNo
                ),
                "RManuNo": (
                    f"R-{journal.manuscriptNo.split('-')[-1]}"
                    if journal.brandName == "hilaris.tex"
                    else journal.manuscriptNo
                ),
                "volume": (
                    f"0{journal.volume}"
                    if len(str(journal.volume)) == 1
                    else str(journal.volume)
                ),
                "issues": (
                    f"0{journal.issues}"
                    if len(str(journal.issues)) == 1
                    else str(journal.issues)
                ),
                "pdfNo": journal.pdfNo,
                "ISSN": journal.ISSN,
                "raw_volume": str(journal.volume),
                "raw_issues": str(journal.issues),
                "imgPath": journal.imgPath,
                "parentLink": str(journal.parentLink),
                "conclusion": gem_info["summary"],
            }
        }
        return output

    @staticmethod
    def _generate_html_and_pdf(journal, output_data):
        """Move all your LaTeX + HTML rendering logic here."""
        # --- Centralized Directory Setup ---
        
        # Create a single directory for all of this journal's pdf, .html, .tex files.
        output_base_dir = pathOfPathLib("Apps/DB/PDFStorePulsus")
        journal_folder = output_base_dir / journal.id
        journal_folder.mkdir(parents=True, exist_ok=True)

        # Create a working directory for output and log files
        output_log_dir = pathOfPathLib("Apps/DB/TempLogsPulsus")
        log_folder = output_log_dir / journal.id
        log_folder.mkdir(parents=True, exist_ok=True)

        print("Step 8.1 : Final response ✔")

        # --- 9: Create HTML file ---
        env_html = Environment(
            loader=FileSystemLoader(pathOfPathLib("Apps/templates/"))
        )
        try:
            html_template = env_html.get_template("Format.html")
            forHtml = copy.deepcopy(output_data[journal.id])

            # Logic for processing references for HTML
            if journal.brandName == "Irjesti.tex":
                start = 0
                for i in forHtml["content"].keys():
                    start += 1
                    storeChangedName = f"[{forHtml['content'][i]['authors_short'].split(', ')[0]} et al., {forHtml['content'][i]['published']}]"
                    forHtml["introduction"] = forHtml["introduction"].replace(
                        f"[{start}].",
                        f"[<a href='#{start}' title='{start}'>{storeChangedName}</a>].</p><p>",
                    )
                    forHtml["description"] = forHtml["description"].replace(
                        f"[{start}].",
                        f"[<a href='#{start}' title='{start}'>{storeChangedName}</a>].</p><p>",
                    )
                    forHtml["discussion"] = forHtml["discussion"].replace(
                        f"[{start}].",
                        f"[<a href='#{start}' title='{start}'>{storeChangedName}</a>].</p><p>",
                    )
            else:
                for i in range(1, len(forHtml["content"]) + 1):
                    forHtml["introduction"] = forHtml["introduction"].replace(
                        f"[{i}].", f"[<a href='#{i}' title='{i}'>{i}</a>].</p><p>"
                    )
                    forHtml["description"] = forHtml["description"].replace(
                        f"[{i}].", f"[<a href='#{i}' title='{i}'>{i}</a>].</p><p>"
                    )
                    forHtml["discussion"] = forHtml["discussion"].replace(
                        f"[{i}].", f"[<a href='#{i}' title='{i}'>{i}</a>].</p><p>"
                    )
                    forHtml["abstract"] = forHtml["abstract"].replace(
                        f"[{i}].", f"[<a href='#{i}' title='{i}'>{i}</a>].</p><p>"
                    )
                    forHtml["conclusion"] = forHtml["conclusion"].replace(
                        f"[{i}].", f"[<a href='#{i}' title='{i}'>{i}</a>].</p><p>"
                    )

            forHtml["description"] = forHtml["description"].replace(r"\n\n", "</p><p>")
            forHtml["description"] = forHtml["description"].replace(r"\n", "</p><p>")

            storeBody = {}

            if journal.brandName == "alliedAcademy.tex":
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Conclusion"] = forHtml["conclusion"]
            elif journal.brandName == "omics.tex":
                storeBody["Abstract"] = forHtml["abstract"]
                storeBody["Keywords"] = forHtml["keywords"]
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Description"] = forHtml["description"]
                storeBody["Conclusion"] = forHtml["conclusion"]
            elif journal.brandName == "hilaris.tex":
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Description"] = forHtml["description"]
                storeBody["Conclusion"] = forHtml["conclusion"]
                storeBody["Acknowledgement"] = None
                storeBody["Conflict_of_Interest"] = None
            elif journal.brandName == "iomc.tex":
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Description"] = forHtml["description"]
                storeBody["Conclusion"] = forHtml["conclusion"]
            elif journal.brandName == "Irjesti.tex":
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Description"] = forHtml["description"]
                storeBody["Discussion"] = forHtml["discussion"]
                storeBody["Conclusion"] = forHtml["conclusion"]
            elif journal.brandName == "imedpub.tex":
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Description"] = forHtml["description"]
                storeBody["Conclusion"] = forHtml["conclusion"]
                storeBody["Acknowledgement"] = None
                storeBody["Conflict_of_Interest"] = None
            else:
                storeBody["Introduction"] = forHtml["introduction"]
                storeBody["Description"] = forHtml["description"]
                storeBody["Conclusion"] = forHtml["conclusion"]

            forHtml["storeBody"] = storeBody

            count = 0
            forHtml["storeRefPart"] = ""
            for i in forHtml["content"].values():
                count += 1
                i["issues"] = f"({i['issues']})" if i.get("issues") else ""

                if journal.brandName == "alliedAcademy.tex":
                    temp = f"""<li><a name="{count}" id="{count}"></a>{i["authors_short"]}. <a href="{i["parentLink"]}" target="_blank">{i["title"]}</a>. {i["journalShortName"]}. {i["published"]};{i["volume"]}{i["issues"]}:{i["pageRangeOrNumber"]}.
                    <p align="right"><a href="{i["url"]}" target="_blank"><u>Indexed at</u></a>, <a href="https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q={'+'.join(i["title"].split(' '))}&btnG=" target="_blank"><u>Google Scholar</u></a>, <a href="https://doi.org/{i["DOI"]}" target="_blank"><u>Crossref</u></a></p></li>"""
                elif journal.brandName == "omics.tex":
                    temp = f"""<li><a name="{count}" id="{count}"></a>{i["authors_short"]} ({i["published"]}) <a href="{i["parentLink"]}" target="_blank">{i["title"]}</a>.{i["journalShortName"]} {i["volume"]}:{i["pageRangeOrNumber"]}.
                    <p align="right"><a href="{i["url"]}" target="_blank"><u>Indexed at</u></a>, <a href="https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q={'+'.join(i["title"].split(' '))}&btnG=" target="_blank"><u>Google Scholar</u></a>, <a href="https://doi.org/{i["DOI"]}" target="_blank"><u>Crossref</u></a></p></li>"""
                elif journal.brandName == "hilaris.tex":
                    temp = f"""<li><a name="{count}" id="{count}"></a>{i["authors_full"]}. <a href="{i["parentLink"]}" target="_blank">"{i["title"]}"</a>.<i>{i["journalShortName"]}</i> {i["volume"]} ({i["published"]}):{i["pageRangeOrNumber"]}.
                    <p align="right"><a href="{i["url"]}" target="_blank"><u>Indexed at</u></a>, <a href="https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q={'+'.join(i["title"].split(' '))}&btnG=" target="_blank"><u>Google Scholar</u></a>, <a href="https://doi.org/{i["DOI"]}" target="_blank"><u>Crossref</u></a></p></li>"""
                elif journal.brandName == "iomc.tex":
                    temp = f"""<li><a name="{count}" id="{count}"></a>{i["authors_short"]} <a href="{i["url"]}" target="_blank">"{i["title"]}"</a>.<i>{i["journalShortName"]}</i> ({i["published"]});{i["volume"]}:{i["pageRangeOrNumber"]}.
                    <p align="right"><a href="{i["url"]}" target="_blank"><u>Indexed at</u></a>, <a href="https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q={'+'.join(i["title"].split(' '))}&btnG=" target="_blank"><u>Google Scholar</u></a>, <a href="https://doi.org/{i["DOI"]}" target="_blank"><u>Crossref</u></a></p></li>"""
                elif journal.brandName == "imedpub.tex":
                    # iMedPub reference format (OMICS standard)
                    temp = f"""<li><a name="{count}" id="{count}"></a>{i["authors_short"]} ({i["published"]}) <a href="{i["parentLink"]}" target="_blank">{i["title"]}</a>. {i["journalShortName"]} {i["volume"]}: {i["pageRangeOrNumber"]}.
                    <p align="right"><a href="{i["url"]}" target="_blank"><u>Indexed at</u></a>, <a href="https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q={'+'.join(i["title"].split(' '))}&btnG=" target="_blank"><u>Google Scholar</u></a>, <a href="https://doi.org/{i["DOI"]}" target="_blank"><u>Crossref</u></a></p></li>"""
                else:
                    temp = f"""<li><a name="{count}" id="{count}"></a>{i["authors_short"]}. <a href="{i["parentLink"]}" target="_blank">{i["title"]}</a>. {i["journalShortName"]}. {i["published"]};{i["volume"]}{i["issues"]}:{i["pageRangeOrNumber"]}.
                    <p align="right"><a href="{i["url"]}" target="_blank"><u>Indexed at</u></a>, <a href="https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q={'+'.join(i["title"].split(' '))}&btnG=" target="_blank"><u>Google Scholar</u></a>, <a href="https://doi.org/{i["DOI"]}" target="_blank"><u>Crossref</u></a></p></li>"""

                forHtml["storeRefPart"] = f"""{forHtml['storeRefPart']}\n{temp}"""

            department_parts = forHtml["authorsDepartment"].split(",")
            if len(department_parts) > 1:
                forHtml["prefixAuthorDepartment"] = f"{department_parts[0]}<br />"
                forHtml["suffixAuthorDepartment"] = (
                    f"{','.join(department_parts[1:])}.<br />"
                )
            else:
                forHtml["prefixAuthorDepartment"] = forHtml["authorsDepartment"]
                forHtml["suffixAuthorDepartment"] = "<br />"

            rendered_html = html_template.render(**forHtml)

            # Save the HTML file inside the journal's dedicated folder
            html_file_path = journal_folder / f"{journal.id}.html"
            html_file_path.write_text(rendered_html, encoding="utf-8")

        except Exception as e:
            raise HTTPException(
                status_code=500, detail=f"Failed to generate HTML file: {str(e)}"
            )

        print("Step 9 : Created HTML file ✔")

        # --- 10: Create PDF file ---
        env_latex = Environment(
            block_start_string=r"\BLOCK{",
            block_end_string="}",
            variable_start_string=r"\VAR{",
            variable_end_string="}",
            comment_start_string=r"\#{",
            comment_end_string="}",
            line_statement_prefix="%%",
            line_comment_prefix="%#",
            trim_blocks=True,
            autoescape=False,
            loader=FileSystemLoader(pathOfPathLib("Apps/templates")),
        )

        def latex_escape(text):
            if not isinstance(text, str):
                return text
            replacements = {
                "&": r"\&",
                "%": r"\%",
                "$": r"\$",
                "#": r"\#",
                "_": r"\_",
                "{": r"\{",
                "}": r"\}",
                "^": r"\^{}",
                "~": r"\textasciitilde{}",
                "\\": r"\textbackslash{}",
                "rizzBro": r"\textbf{",
                "hoez": r"}",
            }
            pattern = re.compile("|".join(re.escape(k) for k in replacements.keys()))
            return pattern.sub(lambda m: replacements[m.group()], text)

        env_latex.filters["latex_escape"] = latex_escape
        template = env_latex.get_template(journal.brandName)

        brand_key = journal.brandName.replace(".tex", "")
        lang_map = LatexLanguageConfig().get_lang_map(brand_key)

        # --- ensure initial PDF has an English preamble and mark language in saved record ---
        default_cfg = lang_map.get("default")

        # Build preamble: polyglossia + the font block stored in default_cfg
        preamble = (
            "\\usepackage{polyglossia}\n"
            + default_cfg["polyglossia"]
            + "\n"
            + default_cfg["font"]
        )
        output_data[journal.id]["preamble"] = preamble
        output_data[journal.id]["lang_name"] = "english"

        # record original language so later translation flow can detect existing language if needed
        output_data[journal.id]["lang"] = "en"

        forPdf = copy.deepcopy(output_data[journal.id])

        if journal.brandName == "imedpub.tex":
            from datetime import datetime, timedelta
            
            def add_working_days(start_date, days):
                current = start_date
                while days > 0:
                    current += timedelta(days=1)
                    if current.weekday() != 6:  # 6 is Sunday
                        days -= 1
                return current
            
            try:
                # Clean unusual hyphens
                received_str = forPdf.get("received", "").replace("‐", "-").replace("\u2010", "-").strip()
                try:
                    dt_received = datetime.strptime(received_str, "%d-%b-%Y")
                except ValueError:
                    dt_received = datetime.strptime(received_str, "%d-%B-%Y")
                
                # Apply rules:
                # Editor assigned = Received + 2 working days
                # Reviewed = Received + 14 working days
                # Revised = Reviewed + 5 working days
                # Published = Revised + 7 working days
                dt_editor = add_working_days(dt_received, 2)
                dt_reviewed = add_working_days(dt_received, 14)
                dt_revised = add_working_days(dt_reviewed, 5)
                dt_published = add_working_days(dt_revised, 7)
                
                forPdf["editorAssigned"] = dt_editor.strftime("%d-%b-%Y")
                forPdf["reviewed"] = dt_reviewed.strftime("%d-%b-%Y")
                forPdf["revised"] = dt_revised.strftime("%d-%b-%Y")
                forPdf["published"] = dt_published.strftime("%d-%b-%Y")
            except Exception as e:
                print(f"iMedPub dynamic date calculation skipped: {e}")

            # -------------------------------------------------------------------
            # iMedPub Post-init fixes (applied right after forPdf is built)
            # -------------------------------------------------------------------

            # Fix 1 — Corresponding Author: the model's addressForCorres
            # intentionally inserts a comma after the first word
            # (e.g. "Zara, Ravi").  For iMedPub we want a plain name.
            raw_author = forPdf.get("author", "")
            # Strip any commas the model or the API may have injected
            clean_author_name = raw_author.replace(",", "").strip()
            # Collapse multiple spaces that stripping commas can leave
            import re as _re
            clean_author_name = _re.sub(r'  +', ' ', clean_author_name)
            forPdf["addressForCorres"] = clean_author_name

            # Fix 2 — Citation author: recompute from the clean name so
            # _format_citation_author_name receives "First Last" not "Last, First".
            forPdf["author_citation"] = PipelineService._format_citation_author(clean_author_name)

            # Fix 3 — Guard raw_volume / raw_issues: if the incoming values
            # are empty strings or None the citation renders "Vol.  No.: X".
            # Fall back to the zero-padded value (minus leading zero) if needed.
            def _clean_num(val) -> str:
                s = str(val).strip() if val is not None else ""
                return s.lstrip("0") or s  # remove leading zeros; keep "0" itself
            forPdf["raw_volume"] = _clean_num(forPdf.get("volume", "") or forPdf.get("raw_volume", ""))
            forPdf["raw_issues"] = _clean_num(forPdf.get("issues", "") or forPdf.get("raw_issues", ""))

            # ===================================================================
            # iMedPub Content Formatting Layer
            # Applied ONLY for imedpub.tex — no other brand is touched.
            # ===================================================================
            import re as _re

            # -------------------------------------------------------------------
            # Requirement 1 — Abbreviation Title Case
            # Fix bad capitalisation in abbreviation expansions such as:
            #   "THe Field Of Cardiovascular Disease (CVD)"
            #   "REmote Patient Monitoring (RPM)"
            #   "Sodium-glucose cotransporter-2 (SGLT2)"
            #
            # Strategy:
            #   1. Find every "(ABBR)" pattern.
            #   2. Walk back through the text to collect the expansion words.
            #   3. Re-capitalise those words using Title Case rules.
            #   4. Preserve abbreviations that look like accepted scientific
            #      names (mixed-case like HFpEF, SGLT2, MACCEs) — we only
            #      touch the expansion text, never the abbreviation itself.
            # -------------------------------------------------------------------

            # Words that should stay lower-case in a Title (stop words)
            _STOP_WORDS = {
                "a", "an", "the", "and", "but", "or", "for", "nor", "on",
                "at", "to", "by", "in", "of", "up", "as", "is", "it",
                "its", "with", "from", "into", "than", "that", "this",
            }

            def _titlecase_word(word: str, force: bool = False) -> str:
                """Capitalise a single word, respecting stop-word rules."""
                if force or word.lower() not in _STOP_WORDS:
                    return word.capitalize()
                return word.lower()

            def _fix_abbreviation_expansions(text: str) -> str:
                """
                Locate every abbreviation (ABBR) and normalise the expansion
                words that immediately precede it in the same sentence.

                Handles:
                - Pure lowercase:  "coronary artery disease (CAD)"
                - Bad mixed caps:  "THe Field Of CVD (CVD)", "REmote Patient (RP)"
                - Hyphenated:      "sodium-glucose cotransporter-2 (SGLT2)"
                - Multi-line gap:  words spanning a \\n\\n boundary are joined
                """

                # Regex: capture 1–8 words (letters, digits, hyphens) before (ABBR)
                # The abbreviation itself: 2-12 chars that start with a capital
                # letter and may contain digits, lower-case (HFpEF, SGLT2).
                abbr_pattern = _re.compile(
                    r'((?:[A-Za-z][A-Za-z0-9\-]*(?:\s+|\\n\\n)){1,8}?)'  # expansion
                    r'(\([A-Z][A-Za-z0-9]{1,11}\))',                       # (ABBR)
                    _re.UNICODE,
                )

                def _normalise_expansion(m: _re.Match) -> str:
                    raw_expansion = m.group(1)
                    abbr = m.group(2)
                    # Split on whitespace (including escaped newlines)
                    words = _re.split(r'\s+|\\n\\n', raw_expansion.strip())
                    words = [w for w in words if w]
                    # Re-case: first word always capitalised, rest respect stop words
                    cased = [
                        _titlecase_word(w, force=(i == 0))
                        for i, w in enumerate(words)
                    ]
                    # Preserve the original whitespace separator between words
                    # (simple join with space — LaTeX will handle line-breaking)
                    return " ".join(cased) + " " + abbr

                return abbr_pattern.sub(_normalise_expansion, text)

            for _sec in ("introduction", "description", "conclusion"):
                if _sec in forPdf and isinstance(forPdf[_sec], str):
                    forPdf[_sec] = _fix_abbreviation_expansions(forPdf[_sec])

            # -------------------------------------------------------------------
            # Requirement 2 — Continuous sequential inline citations
            #
            # The LLM generates [1]–[10] independently in each section.
            # We need a SINGLE continuous sequence across Introduction and
            # Description, capped at [5].  Conclusion gets NO citations.
            #
            # Algorithm:
            #   a) Scan Introduction; keep [1]–[5], remove [6]+.
            #   b) Find the highest citation number kept in Introduction → hi.
            #   c) Scan Description; remap [1]–[10] to start at (hi+1),
            #      keep only up to [5] in the combined sequence, remove rest.
            #   d) Strip all citations from Conclusion.
            # -------------------------------------------------------------------

            _CITE_RE = _re.compile(r'\[(\d+)\](\.)?')

            def _strip_all_citations(text: str) -> str:
                """Remove every [N] marker (and absorb trailing period into sentence)."""
                def _sub(m):
                    return m.group(2) or ""  # keep the period, drop the marker
                return _CITE_RE.sub(_sub, text)

            # Global citation counter across sections for iMedPub
            _global_cite_counter = 0

            def _enforce_sequential_citations(text: str, max_citations_for_section: int, global_max: int = 5) -> str:
                """
                Re-numbers citations sequentially as they appear in the text.
                Stops numbering if max_citations_for_section is reached or if global_max is reached.
                Any subsequent citations are silently dropped.
                """
                nonlocal _global_cite_counter
                section_count = 0

                def _sub(m):
                    nonlocal section_count, _global_cite_counter
                    dot = m.group(2) or ""
                    
                    # If we have room in this section AND room globally
                    if section_count < max_citations_for_section and _global_cite_counter < global_max:
                        section_count += 1
                        _global_cite_counter += 1
                        return f"[{_global_cite_counter}]{dot}"
                    
                    # Otherwise, drop the citation (keep the period)
                    return dot

                return _CITE_RE.sub(_sub, text)

            # Step a: Introduction gets max 3 citations
            if forPdf.get("introduction") and isinstance(forPdf["introduction"], str):
                forPdf["introduction"] = _enforce_sequential_citations(forPdf["introduction"], max_citations_for_section=3)

            # Step b: Description gets the remainder (up to max 5 globally, effectively 2)
            if forPdf.get("description") and isinstance(forPdf["description"], str):
                forPdf["description"] = _enforce_sequential_citations(forPdf["description"], max_citations_for_section=5)

            # Step c: Conclusion gets NO citations
            if forPdf.get("conclusion") and isinstance(forPdf["conclusion"], str):
                forPdf["conclusion"] = _strip_all_citations(forPdf["conclusion"])


        if journal.brandName == "Irjesti.tex":
            start = 0
            for i in forPdf["content"].keys():
                start += 1
                storeChangedName = f"({forPdf['content'][i]['authors_short'].split(', ')[0]} et al., {forPdf['content'][i]['published']})."
                storeChangedName = "rizzBro" + storeChangedName + "hoez"

                forPdf["introduction"] = forPdf["introduction"].replace(
                    f"[{start}].", storeChangedName
                )
                forPdf["description"] = forPdf["description"].replace(
                    f"[{start}].", storeChangedName
                )
                forPdf["discussion"] = forPdf["discussion"].replace(
                    f"[{start}].", storeChangedName
                )


        # Save the .tex file inside the journal's dedicated folder
        tex_file_path = journal_folder / f"{journal.id}.tex"
        # NOTE: tex_file_path.write_text is called by _compile_latex() inside the
        # page-count enforcement engine below — do not write here.


        # =======================================================================
        # XeLaTeX Compilation (with iMedPub page-count enforcement)
        # =======================================================================

        import os
        import shutil

        clean_env = os.environ.copy()
        if "PATH" in clean_env:
            clean_paths = [p for p in clean_env["PATH"].split(os.pathsep) if not p.lower().endswith(".exe")]
            clean_env["PATH"] = os.pathsep.join(clean_paths)

        local_app_data = clean_env.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
        fallback_paths = [
            clean_env.get("PATH", ""),
            os.path.join(local_app_data, r"Programs\MiKTeX\miktex\bin\x64"),
            r"C:\Program Files\MiKTeX\miktex\bin\x64"
        ]
        search_path = os.pathsep.join(fallback_paths)

        xelatex_path = shutil.which("xelatex", path=search_path)
        if not xelatex_path:
            raise HTTPException(
                status_code=500,
                detail="XeLaTeX compiler not found. Please ensure MiKTeX/TeX Live is installed."
            )

        def _run_xelatex(tex_path, cwd, env):
            """Run two xelatex passes (needed for cross-references) and return the log text."""
            log_text = ""
            for pass_num in range(2):
                result = subprocess.run(
                    [xelatex_path, "-interaction=nonstopmode", tex_path.name],
                    capture_output=True,
                    text=True,
                    cwd=cwd,
                    env=env,
                )
                log_text = result.stdout + result.stderr
                if result.returncode != 0:
                    log_file = cwd / f"{tex_path.stem}.log"
                    error_text = "Unknown LaTeX error. Check the log file."
                    if log_file.exists():
                        with open(log_file, "r", errors="replace") as f:
                            lines = f.readlines()
                        snippets = [ln for ln in lines if ln.startswith("! ")]
                        error_text = "\n".join(snippets) or f"LaTeX compilation failed. Full log in {log_file}"
                    raise HTTPException(
                        status_code=500,
                        detail=f"LaTeX compilation failed on pass {pass_num + 1}:\n\n{error_text}",
                    )
            return log_text

        def _detect_page_count(log_text: str, log_file_path) -> int:
            """
            Extract the page count from the XeLaTeX output.
            XeLaTeX prints: 'Output written on <file> (N pages, M bytes).'
            Falls back to reading the .log file directly.
            """
            import re as _re2
            pattern = _re2.compile(r'Output written on .+?\((\d+) page', _re2.IGNORECASE)
            for source in (log_text, ""):
                m = pattern.search(source)
                if m:
                    return int(m.group(1))
            # Fallback: scan the log file
            if log_file_path.exists():
                with open(log_file_path, "r", errors="replace") as f:
                    content = f.read()
                m = pattern.search(content)
                if m:
                    return int(m.group(1))
            return 0

        # -----------------------------------------------------------------------
        # iMedPub page-count enforcement
        # -----------------------------------------------------------------------
        is_imedpub = journal.brandName == "imedpub.tex"
        target_pages = getattr(journal, "pageCount", None) if is_imedpub else None

        # Helper: write + compile a given latex string
        def _compile_latex(latex_source: str) -> tuple[int, str]:
            """Write tex source, compile, return (page_count, log_text)."""
            tex_file_path.write_text(latex_source, encoding="utf-8")
            log_text = _run_xelatex(tex_file_path, journal_folder, clean_env)
            log_file = journal_folder / f"{journal.id}.log"
            pages = _detect_page_count(log_text, log_file)
            return pages, log_text

        # Initial render
        base_latex = template.render(**forPdf)

        if target_pages and is_imedpub:
            print(f"  iMedPub page-count enforcement: target = {target_pages} pages")

            # Adjustment parameters
            MAX_ITERATIONS = 3
            current_latex = base_latex
            actual_pages = 0

            for iteration in range(MAX_ITERATIONS):
                actual_pages, log_text = _compile_latex(current_latex)
                print(f"    Iteration {iteration + 1}: actual={actual_pages}, target={target_pages}")

                if actual_pages == target_pages:
                    print(f"  ✔ Page count matched exactly: {actual_pages}")
                    break

                if PipelineService.gemClient is None:
                    print("  ⚠ Gemini API key not configured; skipping AI page-count adjustment.")
                    break

                # If there's a mismatch, ask the AI to expand or compress
                deficit = max(0, target_pages - actual_pages)
                surplus = max(0, actual_pages - target_pages)
                
                print(f"  ⚠ Page mismatch (Deficit: {deficit}, Surplus: {surplus}). Adjusting content...")
                
                # Get the rewritten sections
                adjusted_sections = PipelineService._adjust_content_length(forPdf, deficit, surplus)
                
                # Update the template variables
                for key in ["introduction", "description", "discussion"]:
                    if key in adjusted_sections and adjusted_sections[key]:
                        forPdf[key] = adjusted_sections[key]
                
                # Re-render the template with the adjusted content
                current_latex = template.render(**forPdf)
                
            else:
                # Max iterations reached — do a final compile with whatever we have
                actual_pages, _ = _compile_latex(current_latex)
                print(f"  ⚠ Page-count enforcement: max iterations reached. Final={actual_pages}, target={target_pages}")

            # No final rewrite needed because _compile_latex already saves the .tex file.

        else:
            # Standard path (non-imedpub, or imedpub without pageCount set)
            _compile_latex(base_latex)


        for ext in [".log", ".aux", ".out"]:
            src = journal_folder / f"{journal.id}{ext}"
            dst = log_folder / f"{journal.id}{ext}"
            if src.exists():
                src.replace(dst)  # move file

        print("Step 10 : Create PDF file ✔")

        return JSONResponse(
            status_code=200,
            content={
                "Status": f"Data added and files generated successfully in PDFStorePulsus/{journal.id}/ ✔."
            },
        )
