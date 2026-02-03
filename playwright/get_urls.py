import requests
from bs4 import BeautifulSoup

url = "https://atos.net/en/"

html = requests.get(url).text
soup = BeautifulSoup(html, "html.parser")

links = []

for a in soup.find_all("a", href=True):
    links.append(a['href'])

for link in links:
    print(link)




# import re
# import requests

# url = "https://www.bolna.ai/"
# text = requests.get(url).text

# urls = re.findall(r'https?://[^\s"\'<>]+', text)
# print(urls)




