# Introduction à Kubernetes : Pods, Deployments et Services

Lab de Mohamed Reda Boujir. Les fichiers et commandes mettent en pratique un Pod Nginx, sa suppression, un Deployment à trois réplicas, la mise à l'échelle `3 → 5 → 1` et le remplacement automatique d'un Pod supprimé. Un complément couvre le Service et le rolling update annoncés dans les objectifs du support.

Les résultats mesurés sont dans `LAB-RESULTATS.json`. Les preuves complètes accompagnent le ZIP du lab : sorties de commandes, objets JSON, requêtes HTTP et événements Kubernetes. Les accès au cluster, clés et certificats privés sont exclus du dépôt et de l'archive.

## Environnement

Windows 11, Docker Desktop, Minikube 1.39.0, Kubernetes et kubectl 1.37.0. Le profil s'appelle `codex-k8s-lab`, avec un seul nœud, deux CPU et une limite mémoire de 2 Go. Le namespace est `lab-kubernetes`. Un kubeconfig séparé évite de modifier le contexte utilisateur habituel.

Le support recommande 20 Go libres et 4 Go de RAM libres. Lors du contrôle, le disque hôte disposait d'environ 10 Go et la mémoire libre Windows était limitée ; le moteur Linux Docker disposait d'environ 6,8 Go disponibles. Le profil du lab réutilise ce moteur, avec un disque demandé de 8 Go et 2 Go de RAM. `--disk-size` ne réserve pas un disque physique indépendant avec le driver Docker. Il ne faut pas prendre ces réglages de démonstration comme un dimensionnement de production.

Les images Nginx officielles sont épinglées par digest pour reproduire les essais. Les aliases `stable-alpine` et `mainline-alpine` servent de noms lisibles ; le digest fixe le contenu réellement utilisé.

## Préparer un cluster et refaire le lab

Installer Docker Desktop, Minikube, kubectl compatible avec la version du serveur et Python 3. Le script `Lab.ps1` utilise les exécutables disponibles dans le PATH, ou les chemins transmis avec `-MinikubePath` et `-KubectlPath`.

Sous PowerShell, dans ce dépôt :

```powershell
.\Lab.ps1 -Action Prepare
python .\run_lab.py --kubectl kubectl --kubeconfig "$PWD\.local\kubeconfig" --context codex-k8s-lab --proofs "$PWD\preuves-rejeu"
```

Le script exige un namespace `lab-kubernetes` absent avant le premier essai. Il refuse de remplacer un lab déjà présent. Pour le rejouer, inspecter puis supprimer uniquement ce namespace avec `Lab.ps1 -Action CleanNamespace`, avant de relancer le script. Ne pas exécuter ce script contre un cluster de production.

Le dossier local `.local/` contient les accès du cluster et reste ignoré par Git. Ne pas le partager.

## Les dix étapes fournies

1. Comprendre les prérequis et le rôle du cluster.
2. Distinguer création/exécution des conteneurs et orchestration.
3. Démarrer Minikube et vérifier `kubectl cluster-info`.
4. Inspecter le nœud et ses ressources avec `get nodes` et `describe node`.
5. Lire le manifeste `pod-nginx.yaml`.
6. Appliquer le Pod, attendre sa disponibilité, consulter `get` et `describe`.
7. Vérifier Nginx en HTTP, consulter ses logs, supprimer le Pod et constater son absence.
8. Lire et appliquer `deployment-nginx.yaml`, avec trois réplicas et un sélecteur cohérent.
9. Passer à cinq, puis à un réplica, en attendant réellement la disponibilité.
10. Supprimer le Pod géré et vérifier son remplacement par un nouveau nom **et un nouvel UID**.

Pour les commandes manuelles ci-dessous, configurer d'abord la session :

```powershell
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
$env:MINIKUBE_HOME = "$PWD\.local\minikube-home"
```

Tous les appels du script fixent explicitement le contexte et le namespace. Exemples manuels :

```powershell
kubectl --context codex-k8s-lab get nodes
kubectl --context codex-k8s-lab apply -f namespace.yaml
kubectl --context codex-k8s-lab apply -f pod-nginx.yaml
kubectl --context codex-k8s-lab -n lab-kubernetes wait --for=condition=Ready pod/mon-premier-pod --timeout=180s
kubectl --context codex-k8s-lab -n lab-kubernetes describe pod mon-premier-pod
kubectl --context codex-k8s-lab -n lab-kubernetes logs mon-premier-pod
kubectl --context codex-k8s-lab -n lab-kubernetes delete pod mon-premier-pod
kubectl --context codex-k8s-lab apply -f deployment-nginx.yaml
kubectl --context codex-k8s-lab -n lab-kubernetes rollout status deployment/deployment-nginx
kubectl --context codex-k8s-lab -n lab-kubernetes scale deployment deployment-nginx --replicas=5
kubectl --context codex-k8s-lab -n lab-kubernetes scale deployment deployment-nginx --replicas=1
kubectl --context codex-k8s-lab -n lab-kubernetes get pods -o wide
```

Le fichier YAML garde `replicas: 3` pour reproduire l'étape initiale. Le test termine à un réplica après des commandes `scale`. Réappliquer le manifeste remet donc la consigne déclarée à trois : c'est un comportement normal.

## Complément : Service, mise à jour et retour arrière

Le Service `service-nginx` est de type `ClusterIP`. Il sélectionne les Pods `app: nginx` et expose le port 80 vers le port nommé `http` des conteneurs. Son adresse et son DNS restent stables lorsque les Pods sont remplacés. Les EndpointSlices identifient les destinations disponibles.

```powershell
kubectl --context codex-k8s-lab apply -f service-nginx.yaml
kubectl --context codex-k8s-lab -n lab-kubernetes get service service-nginx
kubectl --context codex-k8s-lab -n lab-kubernetes get endpointslices
.\Lab.ps1 -Action Open -Port 8088
```

Ouvrir ensuite `http://localhost:8088/`. Le port-forward reste attaché au terminal ; `Ctrl+C` l'arrête. Il permet un accès local, il ne transforme pas le Service en LoadBalancer public.

Pour le rolling update, le script remonte temporairement à trois réplicas. Il configure `maxUnavailable: 0`, `maxSurge: 1` et une readiness probe HTTP. Il remplace l'image stable par l'image mainline épinglée, attend le rollout et vérifie que les nouveaux Pods utilisent l'image attendue. Un Pod de contrôle effectue des requêtes vers le **DNS du Service** avant, pendant et jusqu'à la fin de la mise à jour, avec au moins cent requêtes. Le contrôle ne dépend donc pas d'un port-forward attaché à un seul Pod.

Le script effectue ensuite `rollout undo`, vérifie le retour à l'image initiale, redescend à un réplica, contrôle à nouveau HTTP puis supprime uniquement le Pod de contrôle. Le résultat donne le nombre réel de requêtes réussies et d'erreurs. Il s'agit d'une observation du test, pas d'une garantie absolue d'absence d'interruption.

## Précisions par rapport au support

- Kubernetes utilise un runtime compatible CRI, ici **containerd**. Docker Desktop fournit le moteur qui héberge le nœud Minikube ; Kubernetes moderne n'utilise pas directement Docker Engine via l'ancien dockershim.
- Un Pod peut contenir plusieurs conteneurs qui partagent le réseau. Ils peuvent partager des volumes explicitement montés ; ils n'ont pas automatiquement tous le même système de fichiers.
- `containerPort` documente un port ; il ne crée pas de Service et ne publie pas de port sur Windows.
- Le Deployment gère un ReplicaSet, lequel maintient les Pods souhaités. Un conteneur qui plante peut être redémarré par le kubelet dans le **même Pod** ; supprimer le Pod produit un **nouvel objet** avec un autre UID.
- Un sélecteur qui ne correspond pas aux labels du template est normalement rejeté par validation de l'API. Il ne produit pas simplement un Deployment valide bloqué à `0/3`.
- `Running` ne signifie pas nécessairement `Ready`. Les étapes du script attendent la disponibilité réelle, et le Service retire les endpoints non prêts.
- Passer de cinq à un réplica n'est pas instantané et ne garantit pas, à lui seul, l'absence d'interruption. Supprimer le seul Pod disponible peut créer une coupure jusqu'à son remplacement.
- Sur un seul nœud, plusieurs réplicas protègent contre certaines pannes de processus, pas contre la perte du nœud entier. Ce lab ne démontre aucune haute disponibilité multi-nœuds.
- `cordon` interdit de nouveaux placements ; il ne simule pas une panne. `drain` évacue des charges de façon contrôlée, sous réserve des contraintes et des nœuds disponibles.
- Les événements `Scheduled` et `Pulled` se lisent surtout sur les Pods. Les événements du Deployment/ReplicaSet rendent visibles les changements de réplicas.

## Types de Services à retenir

| Type | Usage |
| --- | --- |
| ClusterIP | Adresse interne au cluster, type utilisé dans ce lab |
| NodePort | Port ouvert sur les nœuds, avec des contraintes d'accès selon le driver local |
| LoadBalancer | Demande un équilibreur externe fourni par l'environnement ; pas automatique sur toute installation locale |
| ExternalName | Alias DNS vers un nom externe, sans proxy de trafic vers des Pods |

## Arrêt et nettoyage

```powershell
.\Lab.ps1 -Action Stop
```

L'arrêt du profil libère ses ressources d'exécution et conserve l'état du lab pour le prochain démarrage. `Start` ou `Open` le relance. Pour retirer seulement les objets de l'exercice, utiliser `CleanNamespace` quand le cluster est démarré. Aucun nettoyage Docker global n'est nécessaire.

Références : [Deployments Kubernetes](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/), [Services Kubernetes](https://kubernetes.io/docs/concepts/services-networking/service/), [démarrage de Minikube](https://minikube.sigs.k8s.io/docs/start/).

## Résultats vérifiés le 10 décembre 2026

| Manipulation | Résultat mesuré |
| --- | --- |
| Cluster local | Un nœud Ready, Kubernetes v1.37.0, runtime containerd |
| Pod autonome | Créé, Ready, Nginx HTTP 200, logs consultés, puis supprimé |
| Deployment | Trois Pods prêts, puis cinq, puis un |
| Auto-réparation | Nouveau nom et nouvel UID après suppression du Pod ; 6,09 secondes mesurées |
| Service ClusterIP | HTTP 200 et page Welcome to nginx |
| Rolling update | 160 requêtes internes réussies, zéro erreur observée pendant la transition |
| Retour arrière | Image stable initiale rétablie et HTTP 200 vérifié |
| État conservé | Un réplica et un Service ; profil arrêté après les vérifications pour libérer la RAM |

La suppression du seul Pod disponible n'est pas un test de zéro interruption. Le contrôle de continuité a été exécuté séparément avec trois réplicas pendant la mise à jour. Les fichiers YAML et les commandes sont publiés dans ce dépôt ; le ZIP fourni contient aussi les preuves JSON et les logs détaillés.
