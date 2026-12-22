# Article Library in the Style of the Legacy Mendeley Desktop

## Objective

A personal application for collecting scientific articles, featuring stored PDFs, metadata automatically populated via DOI, field-based search, tags, ready-to-use citations, and import/export functionality. The entire library is contained within a single database file that can be moved or stored in the cloud.

## Interface Layout

Following the classic three-column design of the original Mendeley:

```text
+------------------+--------------------------------------+----------------------+
| Minha biblioteca | [Pesquisar...] [Campo: Todos v]      | Detalhes do artigo   |
|  Todos           | [+ Adicionar] [Importar] [Exportar]  |  Título              |
|  Adicionados     |--------------------------------------|  Autores             |
|  recentemente    | * o  Autores   Título   Ano  Revista |  Revista, ano, vol.  |
|  Favoritos       | * o  Silva...  ...      2021 ...     |  Resumo              |
|  Não lidos       |   o  Souza...  ...      2019 ...     |  Palavras-chave      |
|  Sem pasta       |   .  ...                             |  Etiquetas           |
| Pastas           |                                      |  DOI / link          |
|  > Doutorado     |                                      |  [Abrir PDF]         |
|    > Cap. 2      |                                      |  [Copiar citação v]  |
| Etiquetas        |                                      |                      |
+------------------+--------------------------------------+----------------------+
```

Visual Style: Professional and information-dense, featuring a compact table, light-gray tones, and a dark red accent color—reminiscent of the original Mendeley.

## Program Features

1. A database stored in a user-selected directory (which can be a cloud-synced folder, such as Google Drive). The database stores both article metadata and the PDF files themselves, whenever available. For the creation of this project, the prototype database will be developed within a GitHub repository.

2. Adding articles
- Via DOI: Paste the DOI (or the doi.org link), and the program will automatically populate the title, authors, journal, year, volume, issue, page range, abstract, and keywords, where available. 
- Via PDF: Upload one or more PDFs; the program searches for the DOI within the first few pages and, if found, automatically populates the data. If not found, the article is added using its filename and flagged as "review data." 
- Manually: A form containing all relevant fields. 
- Duplicate detection: Alerts the user if the DOI already exists in the library.

3. List of articles
- A table displaying read/unread status, authors, title, year, journal, and date added. 
- Sorting functionality by clicking on any column header. 
- Multi-select capability for moving articles between folders, applying tags, exporting, or deleting.

4. Field-based search
- A search box with an adjacent selector for specific fields: All fields, Title, Authors, Abstract, Keywords, Journal, Year, Tags, or DOI. 
- Searches are scoped to the currently selected folder or filter (displayed in the left-hand column). 
- Case-insensitive and accent-insensitive search (e.g., "revisao" will match "Revisão").

5. Organization
- Folders and subfolders. 
- Custom tags, with a filter option for tags in the left-hand column. 
- Read/unread status tracking.

6. Details and reading
- A right-hand panel displaying all article data, which can be edited directly within the panel. 
- An "Update via DOI" button to re-fetch article metadata. 
- A button to navigate to the article's file directory (if a PDF is present). - Button to open the PDF in the system's default viewer.

7. Citations
- "Copy citation" in ABNT, APA, Vancouver, and BibTeX formats, for a single article or a selection of multiple articles.

8. Import and export
- Import BibTeX (.bib) and RIS (.ris) files, with a summary of items added versus those ignored due to duplication. 
- Export the entire library, a specific folder, or selected articles in BibTeX or RIS format.

## Development Roadmap
0. Plan how to execute the project, the most appropriate tools and divide the work among sub-agents. The agents must adopt the conventions in ~/github/multiagent-audit/CLAUDE.agents.md. Use agents provided in Opencode for free. If none is available, use sonnnet with medium effort.
1. Set up the repository structure, including files, the database (which can be relocated), and other necessary components.
2. Implement a three-column interface featuring an article list and a details panel.
3. Add DOI-based data retrieval and duplicate detection.
4. Enable PDF uploads, automatic DOI detection within files, and a built-in PDF viewer.
5. Implement field-based search and sorting.
6. Add support for folders, tags, and read/unread status.
7. Implement citations in ABNT, APA, Vancouver, and BibTeX formats.
8. Add import and export functionality for BibTeX and RIS formats.

## Technical Details

- Backend: Local SQL database.
- Tables:
	- `articles`: type, title, authors (structured list of first/last names), journal, year, volume, issue, pages, publisher, DOI, URL, abstract, keywords, read status, PDF file path, and dates. Each article must have a unique DOI. 
	- `folders`: folder name and parent folder (for subfolders). 
	- `article_folders`: links articles to folders. 
	- `tags` and `article_tags`: tags and links between articles and tags.
- PDFs are stored within the database and can be accessed via the application.
- DOI data: Retrieved from Crossref (`api.crossref.org/works/<doi>`) via a server-side function; no API key required. Abstracts are provided in JATS/XML format and are indeed converted into text.
- DOI detection in PDFs and a PDF reader.
- Search: a column of normalized text (lowercase, without diacritics) for each field, with server-side filtering based on the selected field; the field and search term are included in the URL.
- Citations and BibTeX/RIS: a dedicated module in `src/lib` containing pure functions (for formatting in ABNT/APA/Vancouver styles, and for reading/writing BibTeX and RIS files), covered by automated tests.

**Please ask if any additional information is required.**

## Optional ideas (excluded from the initial version)

- Full-text search within PDFs.
- Detection and merging of duplicates that lack a DOI.
