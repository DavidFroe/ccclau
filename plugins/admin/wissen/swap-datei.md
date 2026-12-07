titel: Swap-Datei anlegen
merkmal: swap_mb
system: debian ubuntu mint
risiko: mittel

# Swap-Datei anlegen

Falls zu wenig RAM/Swap (Merkmal `swap_mb` zu niedrig). Eine Datei wird als Swap
genutzt, ohne eine zweite Partition zu brauchen. Beispiel: 2 GB.

```bash
# Datei anlegen und als Swap formatieren
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

Dauerhaft über `/etc/fstab` (eine Zeile anhängen):

```bash
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Prüfen:

```bash
free -h
swapon --show
```

Entfernen (falls doch nicht gewünscht): `sudo swapoff /swapfile`, Zeile aus
`/etc/fstab` löschen, Datei mit `sudo rm /swapfile` entfernen.

Hinweis: Auf **Btrfs** (ab Kernel 6.1 / btrfs-progs 6.1) stattdessen
`sudo btrfs filesystem mkswapfile --size 2g /swapfile` verwenden (legt die Datei ohne
Copy-on-Write an). Auf **ZFS** sind Swap-Dateien nicht möglich — dort ein eigenes zvol oder
eine Partition nutzen. Falls `fallocate` auf anderen Dateisystemen scheitert:
`sudo dd if=/dev/zero of=/swapfile bs=1M count=2048`.
